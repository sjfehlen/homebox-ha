"""Homebox-ha: a Homebox inventory in Home Assistant."""

from __future__ import annotations

import logging
from datetime import timedelta

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from . import panel, panel_api, sync
from .api import HomeboxClient
from .const import (
    CONF_API_KEY,
    CONF_URL,
    CONF_VERIFY_SSL,
    DOMAIN,
    OPT_ADMIN_ONLY,
    OPT_ALLOW_EDITS,
    OPT_FOLLOW,
    OPT_SCAN_INTERVAL,
    SIGNAL_UPDATED,
)
from .coordinator import HomeboxConfigEntry, HomeboxCoordinator, browser_url

PLATFORMS = [Platform.CALENDAR, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
ENTRY = {vol.Required("config_entry_id"): str}
_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions, the panel's files and its commands."""

    def coordinator_for(call: ServiceCall, edits: bool = True) -> HomeboxCoordinator:
        entry = hass.config_entries.async_get_entry(call.data["config_entry_id"])
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            raise ServiceValidationError("That Homebox is not loaded")
        if edits and not entry.runtime_data.option(OPT_ALLOW_EDITS):
            raise ServiceValidationError("Editing is turned off for this Homebox")
        return entry.runtime_data

    async def refresh(call: ServiceCall) -> None:
        await coordinator_for(call, edits=False).async_refresh()

    async def create_item(call: ServiceCall) -> ServiceResponse:
        coordinator = coordinator_for(call)
        data = call.data
        location = None
        if name := data.get("location"):
            location = await sync.async_location_for(coordinator, name)
        changes = {
            key: data[field]
            for field, key in (
                ("description", "description"),
                ("quantity", "quantity"),
                ("price", "purchasePrice"),
                ("manufacturer", "manufacturer"),
                ("model", "modelNumber"),
                ("serial", "serialNumber"),
            )
            if field in data
        }
        item_id = await coordinator.async_change(
            "create_item", data["name"], location, changes
        )
        return {"item_id": item_id}

    async def add_maintenance(call: ServiceCall) -> None:
        coordinator = coordinator_for(call)
        wanted = call.data["item"].casefold()
        matches = [
            i
            for i in coordinator.data["items"]
            if wanted in (i["id"], i["name"].casefold())
        ]
        if len(matches) != 1:
            raise ServiceValidationError(
                f"{len(matches)} items are called {call.data['item']}"
            )
        day = call.data.get("date") or dt_util.now().date()
        await coordinator.async_change(
            "add_maintenance",
            matches[0]["id"],
            {
                "name": call.data["name"],
                "description": call.data.get("description", ""),
                "scheduledDate": day.isoformat(),
                "completedDate": "",
                "cost": "0",
            },
        )

    async def import_device(call: ServiceCall) -> ServiceResponse:
        coordinator = coordinator_for(call)
        location = None
        if name := call.data.get("location"):
            location = await sync.async_location_for(coordinator, name)
        item_id = await sync.async_import(
            hass,
            coordinator,
            call.data["device_id"],
            location,
            call.data.get("type"),
            call.data.get("tags"),
        )
        return {"item_id": item_id}

    hass.services.async_register(
        DOMAIN,
        "import_device",
        import_device,
        vol.Schema(
            {
                **ENTRY,
                vol.Required("device_id"): cv.string,
                vol.Optional("location"): cv.string,
                vol.Optional("type"): cv.string,
                vol.Optional("tags"): vol.All(cv.ensure_list, [cv.string]),
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    async def ignore_devices(call: ServiceCall) -> None:
        # Changes only this integration's settings, so read-only allows it
        sync.async_set_ignored(
            hass,
            coordinator_for(call, edits=False),
            call.data["device_id"],
            call.data["ignored"],
        )

    hass.services.async_register(
        DOMAIN,
        "ignore_devices",
        ignore_devices,
        vol.Schema(
            {
                **ENTRY,
                vol.Required("device_id"): vol.All(cv.ensure_list, [cv.string]),
                vol.Optional("ignored", default=True): cv.boolean,
            }
        ),
    )
    async def create_tags(call: ServiceCall) -> None:
        await sync.async_tags(coordinator_for(call), call.data["names"])

    hass.services.async_register(
        DOMAIN,
        "create_tags",
        create_tags,
        vol.Schema(
            {**ENTRY, vol.Required("names"): vol.All(cv.ensure_list, [cv.string])}
        ),
    )
    hass.services.async_register(DOMAIN, "refresh", refresh, vol.Schema(ENTRY))
    hass.services.async_register(
        DOMAIN,
        "create_item",
        create_item,
        vol.Schema(
            {
                **ENTRY,
                vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=255)),
                vol.Optional("location"): cv.string,
                vol.Optional("description"): cv.string,
                vol.Optional("quantity"): vol.Coerce(float),
                vol.Optional("price"): vol.Coerce(float),
                vol.Optional("manufacturer"): cv.string,
                vol.Optional("model"): cv.string,
                vol.Optional("serial"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        "add_maintenance",
        add_maintenance,
        vol.Schema(
            {
                **ENTRY,
                vol.Required("item"): cv.string,
                vol.Required("name"): cv.string,
                vol.Optional("date"): cv.date,
                vol.Optional("description"): cv.string,
            }
        ),
    )

    await panel.async_register_static(hass)
    panel_api.async_register(hass)
    return True


def _loaded_entries(hass: HomeAssistant, skip: str | None = None):
    return [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.entry_id != skip and e.state is ConfigEntryState.LOADED
    ]


async def async_setup_entry(hass: HomeAssistant, entry: HomeboxConfigEntry) -> bool:
    client = HomeboxClient(
        async_get_clientsession(hass, entry.data[CONF_VERIFY_SSL]),
        entry.data[CONF_URL],
        entry.data[CONF_API_KEY],
        entry.unique_id,
    )
    coordinator = HomeboxCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def updated() -> None:
        async_dispatcher_send(hass, SIGNAL_UPDATED)

    entry.async_on_unload(coordinator.async_add_listener(updated))
    entry.async_on_unload(entry.add_update_listener(_async_apply_options))
    _async_follow_devices(hass, entry)
    await _async_register_panel(hass, entry)
    updated()
    return True


@callback
def _async_follow_devices(hass: HomeAssistant, entry: HomeboxConfigEntry) -> None:
    """Carry device renames and moves over to linked items, if asked to."""
    coordinator = entry.runtime_data

    async def follow(device_id: str, renamed: bool, moved: bool) -> None:
        try:
            await sync.async_follow(hass, coordinator, device_id, renamed, moved)
        except HomeAssistantError as err:
            _LOGGER.warning("Could not update the Homebox item: %s", err)

    @callback
    def device_changed(event) -> None:
        if event.data["action"] != "update" or not (
            coordinator.option(OPT_FOLLOW) and coordinator.option(OPT_ALLOW_EDITS)
        ):
            return
        renamed = bool({"name", "name_by_user"} & set(event.data["changes"]))
        moved = "area_id" in event.data["changes"]
        if renamed or moved:
            entry.async_create_task(
                hass, follow(event.data["device_id"], renamed, moved)
            )

    entry.async_on_unload(
        hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, device_changed)
    )


async def _async_register_panel(
    hass: HomeAssistant, entry: HomeboxConfigEntry
) -> None:
    """The sidebar entry is admin-only if any Homebox asks for that."""
    admin_only = any(
        e.runtime_data.option(OPT_ADMIN_ONLY)
        for e in [entry, *_loaded_entries(hass, entry.entry_id)]
    )
    await panel.async_register_panel(hass, admin_only)


async def _async_apply_options(
    hass: HomeAssistant, entry: HomeboxConfigEntry
) -> None:
    """Apply changed options without a reload, so an open panel stays put."""
    coordinator = entry.runtime_data
    coordinator.update_interval = timedelta(
        minutes=coordinator.option(OPT_SCAN_INTERVAL)
    )
    await _async_register_panel(hass, entry)
    # The device's link follows a changed address without a reload
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        registry.async_update_device(device.id, configuration_url=browser_url(entry))
    coordinator.async_update_listeners()


async def async_unload_entry(hass: HomeAssistant, entry: HomeboxConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    if not _loaded_entries(hass, entry.entry_id):
        panel.async_remove_panel(hass)
    async_dispatcher_send(hass, SIGNAL_UPDATED)
    return True
