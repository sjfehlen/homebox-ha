"""Websocket commands and photo transfer for the panel."""

from __future__ import annotations

import mimetypes
from functools import wraps
from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import KEY_HASS, KEY_HASS_USER, HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from . import scan, sync
from .api import HomeboxError
from .const import (
    DOMAIN,
    LINK_FIELD,
    BUILTIN_ATTRIBUTES,
    OPT_ADMIN_ONLY,
    OPT_ALLOW_EDITS,
    OPT_DEVICE_ATTRIBUTES,
    OPT_FOLLOW,
    OPT_LINK_URL,
    OPT_SCAN_INTERVAL,
    OPT_WARRANTY_DAYS,
    SIGNAL_UPDATED,
)
from .coordinator import HomeboxCoordinator, browser_url, linked_device

MAX_UPLOAD = 25 * 1024 * 1024
DOCUMENT_KINDS = ["photo", "manual", "warranty", "receipt", "attachment"]
# What Homebox may send that is safe to show from our own origin
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}

UUID = vol.Match(r"^[0-9a-fA-F-]{36}$")
DATE = vol.Any("", vol.Match(r"^\d{4}-\d{2}-\d{2}$"))
MONEY = vol.All(vol.Coerce(float), vol.Range(min=0, max=1e12))
ITEM_CHANGES = vol.Schema(
    {
        vol.Optional("name"): vol.All(cv.string, vol.Length(min=1, max=255)),
        vol.Optional("description"): vol.All(cv.string, vol.Length(max=1000)),
        vol.Optional("notes"): cv.string,
        vol.Optional("quantity"): MONEY,
        vol.Optional("purchasePrice"): MONEY,
        vol.Optional("purchaseDate"): DATE,
        vol.Optional("purchaseFrom"): vol.All(cv.string, vol.Length(max=255)),
        vol.Optional("warrantyExpires"): DATE,
        vol.Optional("warrantyDetails"): cv.string,
        vol.Optional("lifetimeWarranty"): bool,
        vol.Optional("insured"): bool,
        vol.Optional("manufacturer"): cv.string,
        vol.Optional("modelNumber"): cv.string,
        vol.Optional("serialNumber"): cv.string,
        vol.Optional("locationId"): cv.string,
        vol.Optional("tagIds"): [UUID],
        vol.Optional("entityTypeId"): UUID,
        vol.Optional("fields"): [
            {
                vol.Optional("id"): UUID,
                vol.Required("type"): vol.In(["text", "number", "boolean", "time"]),
                vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=255)),
                vol.Optional("textValue", default=""): cv.string,
                vol.Optional("numberValue", default=0): vol.Coerce(int),
                vol.Optional("booleanValue", default=False): bool,
            }
        ],
    }
)


@callback
def _check_access(hass: HomeAssistant, user) -> None:
    """Follow the panel's admin-only setting."""
    panel = hass.data.get(frontend.DATA_PANELS, {}).get(DOMAIN)
    if not user.is_admin and (panel is None or panel.require_admin):
        raise Unauthorized


def _coordinator(hass: HomeAssistant, entry_id: str) -> HomeboxCoordinator:
    entry = hass.config_entries.async_get_entry(entry_id)
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
    ):
        raise HomeAssistantError("That Homebox is not loaded")
    return entry.runtime_data


def _require_edits(coordinator: HomeboxCoordinator) -> None:
    if not coordinator.option(OPT_ALLOW_EDITS):
        raise HomeAssistantError("Editing is turned off for this Homebox")


@callback
def _payload(hass: HomeAssistant) -> dict[str, Any]:
    instances = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is not ConfigEntryState.LOADED:
            continue
        coordinator: HomeboxCoordinator = entry.runtime_data
        instances.append(
            {
                "entry_id": entry.entry_id,
                "title": entry.title,
                "url": browser_url(entry),
                "allow_edits": coordinator.option(OPT_ALLOW_EDITS),
                "error": None
                if coordinator.last_update_success
                else str(coordinator.last_exception),
                "expiring": [i["id"] for i in coordinator.warranties_expiring()],
                "due": [m["id"] for m in coordinator.maintenance_due()],
                **coordinator.data,
            }
        )
    return {"instances": instances}


@websocket_api.websocket_command({"type": f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(hass, connection, msg) -> None:
    _check_access(hass, connection.user)

    @callback
    def send() -> None:
        connection.send_message(
            websocket_api.event_message(msg["id"], _payload(hass))
        )

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_UPDATED, send
    )
    connection.send_result(msg["id"])
    send()


def _command(name: str, schema: dict, edits: bool = True):
    """Register a command that runs against one Homebox."""

    def wrap(func):
        @websocket_api.websocket_command(
            {
                vol.Required("type"): f"{DOMAIN}/{name}",
                vol.Required("entry_id"): str,
                **schema,
            }
        )
        @websocket_api.async_response
        @wraps(func)
        async def handler(hass, connection, msg):
            _check_access(hass, connection.user)
            coordinator = _coordinator(hass, msg["entry_id"])
            if edits:
                _require_edits(coordinator)
            connection.send_result(msg["id"], await func(hass, coordinator, msg))

        return handler

    return wrap


@_command("refresh", {}, edits=False)
async def ws_refresh(hass, coordinator, msg):
    await coordinator.async_refresh()


@_command("item", {vol.Required("item_id"): UUID}, edits=False)
async def ws_item(hass, coordinator, msg):
    try:
        detail = await coordinator.client.item(msg["item_id"])
    except HomeboxError as err:
        raise HomeAssistantError(str(err)) from err
    return {
        **detail,
        "device_id": linked_device(detail),
        "photos": [
            a["id"]
            for a in detail.get("attachments") or []
            if a.get("type") == "photo" and a.get("mimeType") in IMAGE_TYPES
        ],
    }


@_command(
    "scan",
    {vol.Required("code"): vol.All(cv.string, vol.Length(min=1, max=2048))},
    edits=False,
)
async def ws_scan(hass, coordinator, msg):
    code = msg["code"].strip()
    entry_id = coordinator.config_entry.entry_id
    matches = scan.find(coordinator.data, code)
    if not matches:
        # It may have been added in Homebox since the last refresh
        await coordinator.async_refresh()
        matches = scan.find(coordinator.data, code)
    label = scan.parse_label(code)
    # A label's id is unique, so it may name something in another collection.
    # Asset IDs and product codes repeat between collections, so those don't.
    if not matches and label and label[0] == "entity":
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            if matches := scan.find(entry.runtime_data.data, code):
                entry_id = entry.entry_id
                break
    return {
        "code": code,
        "label": label is not None,
        "matches": [{**m, "entry_id": entry_id} for m in matches],
    }


@_command(
    "save_item",
    {vol.Required("item_id"): UUID, vol.Required("changes"): ITEM_CHANGES},
)
async def ws_save_item(hass, coordinator, msg):
    changes = dict(msg["changes"])
    if "fields" in changes:
        # The device link is ours to manage, so an edit can't drop or forge it
        current = await coordinator.async_change("item", msg["item_id"])
        changes["fields"] = [
            f for f in changes["fields"] if f["name"] != LINK_FIELD
        ] + [f for f in current.get("fields") or [] if f["name"] == LINK_FIELD]
    await coordinator.async_change("update_item", msg["item_id"], changes)


@_command("create_item", {vol.Required("changes"): ITEM_CHANGES})
async def ws_create_item(hass, coordinator, msg):
    changes = dict(msg["changes"])
    name = changes.pop("name", None)
    if not name:
        raise HomeAssistantError("Give the item a name")
    location = changes.pop("locationId", None)
    return await coordinator.async_change("create_item", name, location, changes)


@_command(
    "add_maintenance",
    {
        vol.Required("item_id"): UUID,
        vol.Required("name"): vol.All(cv.string, vol.Length(min=1)),
        vol.Required("date"): vol.Match(r"^\d{4}-\d{2}-\d{2}$"),
        vol.Optional("description", default=""): cv.string,
    },
)
async def ws_add_maintenance(hass, coordinator, msg):
    await coordinator.async_change(
        "add_maintenance",
        msg["item_id"],
        {
            "name": msg["name"],
            "description": msg["description"],
            "scheduledDate": msg["date"],
            "completedDate": "",
            "cost": "0",
        },
    )


@_command(
    "complete_maintenance",
    {vol.Required("maintenance_id"): UUID, vol.Optional("cost", default=0): MONEY},
)
async def ws_complete_maintenance(hass, coordinator, msg):
    entry = next(
        (
            m
            for m in coordinator.data["maintenance"]
            if m["id"] == msg["maintenance_id"]
        ),
        None,
    )
    if entry is None:
        raise HomeAssistantError("That entry no longer exists")
    await coordinator.async_change(
        "update_maintenance",
        entry["id"],
        {
            "name": entry["name"],
            "description": entry["description"],
            "scheduledDate": entry["scheduled"] or "",
            "completedDate": dt_util.now().date().isoformat(),
            "cost": str(msg["cost"]),
        },
    )


@_command("devices", {}, edits=False)
async def ws_devices(hass, coordinator, msg):
    return sync.devices(hass, coordinator)


@_command(
    "link",
    {vol.Required("item_id"): UUID, vol.Required("device_id"): vol.Any(str, None)},
)
async def ws_link(hass, coordinator, msg):
    await sync.async_link(hass, coordinator, msg["item_id"], msg["device_id"])


@_command(
    "import",
    {vol.Required("device_id"): cv.string, vol.Optional("location_id"): cv.string},
)
async def ws_import(hass, coordinator, msg):
    return await sync.async_import(
        hass, coordinator, msg["device_id"], msg.get("location_id")
    )


@_command("create_locations", {vol.Required("names"): [cv.string]})
async def ws_create_locations(hass, coordinator, msg):
    for name in msg["names"]:
        await sync.async_location_for(coordinator, name)


@_command(
    "ignore",
    {vol.Required("device_id"): cv.string, vol.Required("ignored"): bool},
)
async def ws_ignore(hass, coordinator, msg):
    sync.async_set_ignored(hass, coordinator, [msg["device_id"]], msg["ignored"])


def _location(coordinator: HomeboxCoordinator, location_id: str) -> dict[str, Any]:
    for location in coordinator.data["locations"]:
        if location["id"] == location_id:
            return location
    raise HomeAssistantError("That location no longer exists")


@_command(
    "save_location",
    {
        vol.Optional("location_id"): UUID,
        vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=255)),
        vol.Required("parent_id"): vol.Any("", UUID),
        vol.Optional("type_id"): UUID,
    },
)
async def ws_save_location(hass, coordinator, msg):
    location_id, parent = msg.get("location_id"), msg["parent_id"]
    if not location_id:
        made = await coordinator.async_change(
            "create_location", msg["name"], parent or None, msg.get("type_id")
        )
        return made["id"]
    # Never move a place inside itself
    step = parent
    while step:
        if step == location_id:
            raise HomeAssistantError("A place can't go inside itself")
        step = _location(coordinator, step)["parent"]
    changes = {"name": msg["name"], "parentId": parent}
    if "type_id" in msg:
        changes["entityTypeId"] = msg["type_id"]
    await coordinator.async_change("update_item", location_id, changes)
    return location_id


@_command("delete_location", {vol.Required("location_id"): UUID})
async def ws_delete_location(hass, coordinator, msg):
    location_id = msg["location_id"]
    await coordinator.async_refresh()
    if not coordinator.last_update_success:
        raise HomeAssistantError("Couldn't check what is in it, so nothing was deleted")
    _location(coordinator, location_id)
    data = coordinator.data
    if any(
        i["location_id"] == location_id for i in data["items"] + data["archived"]
    ) or any(loc["parent"] == location_id for loc in data["locations"]):
        raise HomeAssistantError("Move or delete what is inside it first")
    await coordinator.async_change("delete_entity", location_id)


@_command("delete_item", {vol.Required("item_id"): UUID})
async def ws_delete_item(hass, coordinator, msg):
    data = coordinator.data
    # Only items: a location id here would skip the emptiness check
    if not any(i["id"] == msg["item_id"] for i in data["items"] + data["archived"]):
        raise HomeAssistantError("That item no longer exists")
    await coordinator.async_change("delete_entity", msg["item_id"])


def _maintenance(coordinator: HomeboxCoordinator, entry_id: str) -> dict[str, Any]:
    for entry in coordinator.data["maintenance"]:
        if entry["id"] == entry_id:
            return entry
    raise HomeAssistantError("That entry no longer exists")


@_command(
    "save_maintenance",
    {
        vol.Required("maintenance_id"): UUID,
        vol.Required("name"): vol.All(cv.string, vol.Length(min=1)),
        vol.Required("description"): cv.string,
        vol.Required("scheduled"): DATE,
        vol.Required("completed"): DATE,
        vol.Required("cost"): MONEY,
    },
)
async def ws_save_maintenance(hass, coordinator, msg):
    _maintenance(coordinator, msg["maintenance_id"])
    if not msg["scheduled"] and not msg["completed"]:
        raise HomeAssistantError("Give it a due date or a done date")
    await coordinator.async_change(
        "update_maintenance",
        msg["maintenance_id"],
        {
            "name": msg["name"],
            "description": msg["description"],
            "scheduledDate": msg["scheduled"],
            "completedDate": msg["completed"],
            "cost": str(msg["cost"]),
        },
    )


@_command("delete_maintenance", {vol.Required("maintenance_id"): UUID})
async def ws_delete_maintenance(hass, coordinator, msg):
    await coordinator.async_change("delete_maintenance", msg["maintenance_id"])


@_command(
    "save_tag",
    {
        vol.Optional("tag_id"): UUID,
        vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=255)),
        vol.Required("color"): vol.Any("", vol.Match(r"^#[0-9a-fA-F]{6}$")),
    },
)
async def ws_save_tag(hass, coordinator, msg):
    if "tag_id" not in msg:
        await coordinator.async_change(
            "create_tag", msg["name"], color=msg["color"]
        )
        return
    tag = next((t for t in coordinator.data["tags"] if t["id"] == msg["tag_id"]), None)
    if tag is None:
        raise HomeAssistantError("That tag no longer exists")
    await coordinator.async_change(
        "update_tag", tag["id"], {**tag, "name": msg["name"], "color": msg["color"]}
    )


@_command("delete_tag", {vol.Required("tag_id"): UUID})
async def ws_delete_tag(hass, coordinator, msg):
    await coordinator.async_change("delete_tag", msg["tag_id"])


@_command(
    "save_attachment",
    {
        vol.Required("item_id"): UUID,
        vol.Required("attachment_id"): UUID,
        vol.Required("title"): vol.All(cv.string, vol.Length(min=1, max=255)),
        vol.Required("kind"): vol.In(DOCUMENT_KINDS),
        vol.Required("primary"): bool,
    },
)
async def ws_save_attachment(hass, coordinator, msg):
    await coordinator.async_change(
        "update_attachment",
        msg["item_id"],
        msg["attachment_id"],
        {"title": msg["title"], "type": msg["kind"], "primary": msg["primary"]},
    )


@_command(
    "delete_attachment",
    {vol.Required("item_id"): UUID, vol.Required("attachment_id"): UUID},
)
async def ws_delete_attachment(hass, coordinator, msg):
    await coordinator.async_change(
        "delete_attachment", msg["item_id"], msg["attachment_id"]
    )


@_command(
    "add_link",
    {
        vol.Required("item_id"): UUID,
        vol.Required("url"): vol.Match(r"^https?://\S+$"),
        vol.Required("title"): vol.All(cv.string, vol.Length(min=1, max=255)),
        vol.Required("kind"): vol.In(DOCUMENT_KINDS),
    },
)
async def ws_add_link(hass, coordinator, msg):
    await coordinator.async_change(
        "add_link", msg["item_id"], msg["url"], msg["title"], msg["kind"]
    )


# The options the panel's settings page can change
SETTINGS = (
    OPT_SCAN_INTERVAL,
    OPT_WARRANTY_DAYS,
    OPT_ADMIN_ONLY,
    OPT_ALLOW_EDITS,
    OPT_FOLLOW,
    OPT_LINK_URL,
    OPT_DEVICE_ATTRIBUTES,
)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/settings", vol.Required("entry_id"): str}
)
@websocket_api.require_admin
@callback
def ws_settings(hass, connection, msg) -> None:
    coordinator = _coordinator(hass, msg["entry_id"])
    fields = {
        name
        for item in coordinator.data["items"]
        for name in item["attributes"]
    }
    chosen = coordinator.option(OPT_DEVICE_ATTRIBUTES)
    connection.send_result(
        msg["id"],
        {
            **{key: coordinator.option(key) for key in SETTINGS},
            "attributes": [
                *sorted(
                    (fields | set(chosen)) - set(BUILTIN_ATTRIBUTES), key=str.casefold
                ),
                *BUILTIN_ATTRIBUTES,
            ],
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save_settings",
        vol.Required("entry_id"): str,
        vol.Required("settings"): vol.Schema(
            {
                vol.Optional(OPT_SCAN_INTERVAL): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=1440)
                ),
                vol.Optional(OPT_WARRANTY_DAYS): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=730)
                ),
                vol.Optional(OPT_ADMIN_ONLY): bool,
                vol.Optional(OPT_ALLOW_EDITS): bool,
                vol.Optional(OPT_FOLLOW): bool,
                vol.Optional(OPT_LINK_URL): vol.Any(
                    "", vol.Match(r"^(?i:https?)://[^\s/]\S*$")
                ),
                vol.Optional(OPT_DEVICE_ATTRIBUTES): [
                    vol.All(cv.string, vol.Length(min=1, max=255))
                ],
            }
        ),
    }
)
@websocket_api.require_admin
@callback
def ws_save_settings(hass, connection, msg) -> None:
    """Change the integration's options; admins only, even with editing off."""
    entry = _coordinator(hass, msg["entry_id"]).config_entry
    changes = dict(msg["settings"])
    if OPT_LINK_URL in changes:
        changes[OPT_LINK_URL] = changes[OPT_LINK_URL].rstrip("/")
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, **changes}
    )
    connection.send_result(msg["id"])


class FileView(HomeAssistantView):
    """Hand files through, so the browser never needs the Homebox key.

    Only raster images are shown in place. Everything else downloads, so a
    stored file can never run as a page on Home Assistant's own origin.
    """

    url = f"/api/{DOMAIN}/{{entry_id}}/file/{{item_id}}/{{attachment_id}}"
    name = f"api:{DOMAIN}:file"

    async def get(self, request, entry_id, item_id, attachment_id):
        hass = request.app[KEY_HASS]
        _check_access(hass, request[KEY_HASS_USER])
        try:
            body, content_type = await _coordinator(
                hass, entry_id
            ).client.attachment(UUID(item_id), UUID(attachment_id))
        except (HomeboxError, HomeAssistantError, vol.Invalid):
            return web.Response(status=404)
        headers = {"X-Content-Type-Options": "nosniff"}
        if content_type not in IMAGE_TYPES:
            extension = mimetypes.guess_extension(content_type) or ""
            headers["Content-Disposition"] = (
                f'attachment; filename="homebox-file{extension}"'
            )
            content_type = "application/octet-stream"
        return web.Response(body=body, content_type=content_type, headers=headers)


class QrView(HomeAssistantView):
    """A QR code that opens an item or a place in Homebox."""

    url = f"/api/{DOMAIN}/{{entry_id}}/qr/{{entity_id}}"
    name = f"api:{DOMAIN}:qr"

    async def get(self, request, entry_id, entity_id):
        hass = request.app[KEY_HASS]
        _check_access(hass, request[KEY_HASS_USER])
        try:
            coordinator = _coordinator(hass, entry_id)
            data = coordinator.data
            if any(loc["id"] == entity_id for loc in data["locations"]):
                page = "location"
            elif any(i["id"] == entity_id for i in data["items"] + data["archived"]):
                page = "item"
            else:
                return web.Response(status=404)
            base = browser_url(coordinator.config_entry)
            body, content_type = await coordinator.client.qrcode(
                f"{base}/{page}/{entity_id}"
            )
        except (HomeboxError, HomeAssistantError):
            return web.Response(status=404)
        return web.Response(body=body, content_type=content_type)


class UploadView(HomeAssistantView):
    url = f"/api/{DOMAIN}/{{entry_id}}/upload/{{item_id}}"
    name = f"api:{DOMAIN}:upload"

    async def post(self, request, entry_id, item_id):
        hass = request.app[KEY_HASS]
        _check_access(hass, request[KEY_HASS_USER])
        request._client_max_size = MAX_UPLOAD
        try:
            coordinator = _coordinator(hass, entry_id)
            _require_edits(coordinator)
            form = await request.post()
            field, kind = form.get("file"), form.get("kind", "photo")
            if field is None or kind not in DOCUMENT_KINDS:
                return self.json_message("Choose a file and what it is", 400)
            if kind == "photo" and field.content_type not in IMAGE_TYPES:
                return self.json_message("A photo must be JPEG, PNG, WebP or GIF", 400)
            data = await hass.async_add_executor_job(field.file.read)
            await coordinator.async_change(
                "upload",
                UUID(item_id),
                field.filename,
                data,
                field.content_type,
                kind,
            )
        except (HomeAssistantError, vol.Invalid) as err:
            return self.json_message(str(err), 400)
        return self.json_message("ok")


@callback
def async_register(hass: HomeAssistant) -> None:
    for command in (
        ws_subscribe,
        ws_refresh,
        ws_item,
        ws_scan,
        ws_save_item,
        ws_create_item,
        ws_add_maintenance,
        ws_complete_maintenance,
        ws_devices,
        ws_link,
        ws_import,
        ws_create_locations,
        ws_ignore,
        ws_save_location,
        ws_delete_location,
        ws_delete_item,
        ws_save_maintenance,
        ws_delete_maintenance,
        ws_save_tag,
        ws_delete_tag,
        ws_save_attachment,
        ws_delete_attachment,
        ws_add_link,
        ws_settings,
        ws_save_settings,
    ):
        websocket_api.async_register_command(hass, command)
    for view in (FileView, QrView, UploadView):
        hass.http.register_view(view)
