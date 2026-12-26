"""Matching Home Assistant devices and areas with Homebox items and locations."""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, LINK_FIELD, OPT_IGNORED
from .coordinator import HomeboxCoordinator


def _name(device: dr.DeviceEntry) -> str:
    return device.name_by_user or device.name or ""


def _physical(device: dr.DeviceEntry) -> bool:
    """Leave out services, disabled devices and our own."""
    return (
        device.entry_type is None
        and device.disabled_by is None
        and bool(device.manufacturer or device.model)
        and not any(domain == DOMAIN for domain, _ in device.identifiers)
    )


def _score(device: dr.DeviceEntry, item: dict[str, Any]) -> float:
    if device.serial_number and item["serial"] == device.serial_number:
        return 1.0
    score = SequenceMatcher(None, _name(device).lower(), item["name"].lower()).ratio()
    models = {m.lower() for m in (device.model, device.model_id) if m}
    if item["model"].lower() in models:
        score = max(score, 0.8)
    return score


def _all(coordinator: HomeboxCoordinator) -> list[dict[str, Any]]:
    return coordinator.data["items"] + coordinator.data["archived"]


def devices(hass: HomeAssistant, coordinator: HomeboxCoordinator) -> dict[str, Any]:
    """Every physical device, what it is linked to and what it might be."""
    areas = ar.async_get(hass)
    items = coordinator.data["items"]
    linked = {i["device_id"]: i for i in _all(coordinator) if i["device_id"]}
    free = [i for i in items if not i["device_id"]]
    ignored = set(coordinator.config_entry.options.get(OPT_IGNORED, []))
    out = []
    for device in dr.async_get(hass).devices.values():
        if not _physical(device):
            continue
        area = areas.async_get_area(device.area_id) if device.area_id else None
        item = linked.get(device.id)
        matches = []
        if not item:
            scored = sorted(
                ((_score(device, i), i) for i in free), key=lambda p: -p[0]
            )
            matches = [i["id"] for score, i in scored[:3] if score >= 0.55]
        out.append(
            {
                "id": device.id,
                "name": _name(device),
                "manufacturer": device.manufacturer or "",
                "model": device.model or "",
                "area": area.name if area else "",
                "item_id": item and item["id"],
                "item_name": item and item["name"],
                "matches": matches,
                "ignored": device.id in ignored,
            }
        )
    locations = {loc["name"].casefold() for loc in coordinator.data["locations"]}
    return {
        "devices": sorted(out, key=lambda d: (d["area"], d["name"].lower())),
        "missing_areas": sorted(
            a.name
            for a in areas.async_list_areas()
            if a.name.casefold() not in locations
        ),
    }


@callback
def async_set_ignored(
    hass: HomeAssistant,
    coordinator: HomeboxCoordinator,
    device_ids: list[str],
    ignored: bool,
) -> None:
    entry = coordinator.config_entry
    current = set(entry.options.get(OPT_IGNORED, []))
    current = current | set(device_ids) if ignored else current - set(device_ids)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, OPT_IGNORED: sorted(current)}
    )


def _device(hass: HomeAssistant, device_id: str) -> dr.DeviceEntry:
    if device := dr.async_get(hass).async_get(device_id):
        return device
    raise HomeAssistantError("That device no longer exists")


def _details(device: dr.DeviceEntry) -> dict[str, str]:
    values = {
        "manufacturer": device.manufacturer,
        "modelNumber": device.model_id or device.model,
        "serialNumber": device.serial_number,
    }
    return {k: v for k, v in values.items() if v}


def _link_fields(fields: list[dict[str, Any]], device_id: str | None) -> list:
    kept = [f for f in fields or [] if f["name"] != LINK_FIELD]
    if device_id:
        kept.append({"type": "text", "name": LINK_FIELD, "textValue": device_id})
    return kept


async def async_link(
    hass: HomeAssistant,
    coordinator: HomeboxCoordinator,
    item_id: str,
    device_id: str | None,
    unlink_from: str | None = None,
) -> None:
    """Point an item at a device, filling in only what the item lacks."""
    current = await coordinator.async_change("item", item_id)
    changes: dict[str, Any] = {}
    if device_id:
        if any(
            i["device_id"] == device_id and i["id"] != item_id
            for i in _all(coordinator)
        ):
            raise HomeAssistantError("That device is already linked to another item")
        changes = {
            key: value
            for key, value in _details(_device(hass, device_id)).items()
            if not current.get(key)
        }
    changes["fields"] = _link_fields(current.get("fields"), device_id)
    if device_id and (brand := _device(hass, device_id).manufacturer):
        own = [t["id"] for t in current.get("tags") or []]
        new = await async_tags(coordinator, [brand])
        changes["tagIds"] = own + [t for t in new if t not in own]
    await coordinator.async_change("update_item", item_id, changes)


async def async_location_for(
    coordinator: HomeboxCoordinator, name: str
) -> str:
    """The location with this name, made if there is none."""
    for location in coordinator.data["locations"]:
        if location["name"].casefold() == name.casefold():
            return location["id"]
    return (await coordinator.async_change("create_location", name))["id"]


def _within(
    locations: list[dict[str, Any]], location_id: str | None, ancestor: str
) -> bool:
    """Whether a location is the ancestor, or somewhere inside it."""
    parents = {loc["id"]: loc["parent"] for loc in locations}
    while location_id:
        if location_id == ancestor:
            return True
        location_id = parents.get(location_id)
    return False


async def async_follow(
    hass: HomeAssistant,
    coordinator: HomeboxCoordinator,
    device_id: str,
    renamed: bool,
    moved: bool,
) -> None:
    """Give a linked item its device's new name or area."""
    # One at a time, so devices moved together share one new location
    async with coordinator.follow_lock:
        device = dr.async_get(hass).async_get(device_id)
        if not device:
            return
        # Archived items are retired or in storage, so they stay put
        for item in coordinator.data["items"]:
            if item["device_id"] != device_id:
                continue
            changes: dict[str, Any] = {}
            if renamed and _name(device) and _name(device) != item["name"]:
                changes["name"] = _name(device)
            area = device.area_id and ar.async_get(hass).async_get_area(device.area_id)
            if moved and area:
                location = await async_location_for(coordinator, area.name)
                # A tub or shelf inside the room is more exact than the room
                if not _within(
                    coordinator.data["locations"], item["location_id"], location
                ):
                    changes["locationId"] = location
            if changes:
                await coordinator.async_change("update_item", item["id"], changes)


async def async_tags(coordinator: HomeboxCoordinator, names: list[str]) -> list[str]:
    """The ids of these tags, making any that are missing."""
    ids = []
    for name in names:
        found = next(
            (
                t
                for t in coordinator.data["tags"]
                if t["name"].casefold() == name.casefold()
            ),
            None,
        )
        ids.append((found or await coordinator.async_change("create_tag", name))["id"])
    return ids


async def async_import(
    hass: HomeAssistant,
    coordinator: HomeboxCoordinator,
    device_id: str,
    location_id: str | None = None,
    type_name: str | None = None,
    tags: list[str] | None = None,
) -> str:
    """Make a new item from a device."""
    device = _device(hass, device_id)
    if any(i["device_id"] == device_id for i in _all(coordinator)):
        raise HomeAssistantError("That device is already linked to an item")
    if not location_id:
        area = device.area_id and ar.async_get(hass).async_get_area(device.area_id)
        if area:
            location_id = await async_location_for(coordinator, area.name)
        elif coordinator.data["locations"]:
            raise HomeAssistantError(
                "This device has no area, so choose a location for it"
            )
    changes: dict[str, Any] = {
        **_details(device),
        "fields": _link_fields([], device_id),
    }
    if type_name:
        kind = next(
            (
                t
                for t in coordinator.data["types"]
                if t["name"].casefold() == type_name.casefold()
            ),
            None,
        )
        if not kind:
            raise HomeAssistantError(f"Homebox has no item type called {type_name}")
        changes["entityTypeId"] = kind["id"]
    names = [*(tags or []), *([device.manufacturer] if device.manufacturer else [])]
    if names:
        # A tag asked for by the brand's own name is only added once
        changes["tagIds"] = list(
            dict.fromkeys(await async_tags(coordinator, names))
        )
    return await coordinator.async_change(
        "create_item", _name(device) or "Device", location_id, changes
    )
