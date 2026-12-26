"""Websocket commands and photo transfer for the panel."""

from __future__ import annotations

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

from . import sync
from .api import HomeboxError
from .const import DOMAIN, OPT_ALLOW_EDITS, OPT_IGNORED, SIGNAL_UPDATED
from .coordinator import HomeboxCoordinator, linked_device

MAX_PHOTO = 10 * 1024 * 1024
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
                "url": entry.data["url"],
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
            if a.get("type") == "photo"
        ],
    }


@_command(
    "save_item",
    {vol.Required("item_id"): UUID, vol.Required("changes"): ITEM_CHANGES},
)
async def ws_save_item(hass, coordinator, msg):
    await coordinator.async_change("update_item", msg["item_id"], msg["changes"])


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
    entry = coordinator.config_entry
    ignored = set(entry.options.get(OPT_IGNORED, []))
    ignored.symmetric_difference_update(
        {msg["device_id"]} if (msg["device_id"] in ignored) != msg["ignored"] else ()
    )
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, OPT_IGNORED: sorted(ignored)}
    )


class PhotoView(HomeAssistantView):
    """Hand photos through, so the browser never needs the Homebox key."""

    url = f"/api/{DOMAIN}/{{entry_id}}/photo/{{item_id}}/{{attachment_id}}"
    name = f"api:{DOMAIN}:photo"

    async def get(self, request, entry_id, item_id, attachment_id):
        hass = request.app[KEY_HASS]
        _check_access(hass, request[KEY_HASS_USER])
        try:
            body, content_type = await _coordinator(
                hass, entry_id
            ).client.attachment(UUID(item_id), UUID(attachment_id))
        except (HomeboxError, HomeAssistantError, vol.Invalid):
            return web.Response(status=404)
        if content_type not in IMAGE_TYPES:
            return web.Response(status=415)
        return web.Response(body=body, content_type=content_type)


class UploadView(HomeAssistantView):
    url = f"/api/{DOMAIN}/{{entry_id}}/upload/{{item_id}}"
    name = f"api:{DOMAIN}:upload"

    async def post(self, request, entry_id, item_id):
        hass = request.app[KEY_HASS]
        _check_access(hass, request[KEY_HASS_USER])
        request._client_max_size = MAX_PHOTO
        try:
            coordinator = _coordinator(hass, entry_id)
            _require_edits(coordinator)
            field = (await request.post()).get("file")
            if field is None or field.content_type not in IMAGE_TYPES:
                return self.json_message("Send a JPEG, PNG, WebP or GIF", 400)
            data = await hass.async_add_executor_job(field.file.read)
            await coordinator.async_change(
                "upload_photo",
                UUID(item_id),
                field.filename,
                data,
                field.content_type,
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
        ws_save_item,
        ws_create_item,
        ws_add_maintenance,
        ws_complete_maintenance,
        ws_devices,
        ws_link,
        ws_import,
        ws_create_locations,
        ws_ignore,
    ):
        websocket_api.async_register_command(hass, command)
    hass.http.register_view(PhotoView)
    hass.http.register_view(UploadView)
