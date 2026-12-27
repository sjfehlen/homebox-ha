"""Totals and things needing attention."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
import re
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import BUILTIN_ATTRIBUTES, OPT_DEVICE_ATTRIBUTES
from .coordinator import HomeboxConfigEntry, HomeboxCoordinator, device_info


# "2× AAA" or "2x AAA"
CELLS = re.compile(r"\s*(\d+)\s*[×x]\s*(\S.*?)\s*")


def _battery_attributes(value: Any) -> dict[str, Any] | None:
    """What battery trackers such as Maintenance Supporter read off a sensor."""
    if not isinstance(value, str):
        return None
    if cells := CELLS.fullmatch(value):
        return {"battery_type": cells[2], "battery_quantity": int(cells[1])}
    if value.strip().lower() == "rechargeable":
        return {"battery_type": "Rechargeable", "battery_quantity": 1}
    return None


@dataclass(frozen=True, kw_only=True)
class HomeboxSensorDescription(SensorEntityDescription):
    value: Callable[[HomeboxCoordinator], Any]
    attributes: Callable[[HomeboxCoordinator], dict[str, Any]] | None = None


def _value(coordinator: HomeboxCoordinator, insured_only: bool = False) -> float:
    return round(
        sum(
            i["price"] * i["quantity"]
            for i in coordinator.data["items"]
            if i["insured"] or not insured_only
        ),
        2,
    )


SENSORS = (
    HomeboxSensorDescription(
        key="items",
        icon="mdi:package-variant-closed",
        value=lambda c: len(c.data["items"]),
    ),
    HomeboxSensorDescription(
        key="locations",
        icon="mdi:map-marker",
        value=lambda c: len(c.data["locations"]),
    ),
    HomeboxSensorDescription(
        key="total_value", device_class=SensorDeviceClass.MONETARY, value=_value
    ),
    HomeboxSensorDescription(
        key="insured_value",
        device_class=SensorDeviceClass.MONETARY,
        value=lambda c: _value(c, True),
    ),
    HomeboxSensorDescription(
        key="warranties_expiring",
        icon="mdi:shield-alert",
        value=lambda c: len(c.warranties_expiring()),
        attributes=lambda c: {
            "items": [
                {"name": i["name"], "expires": i["warranty"]}
                for i in c.warranties_expiring()[:20]
            ]
        },
    ),
    HomeboxSensorDescription(
        key="maintenance_due",
        icon="mdi:wrench-clock",
        value=lambda c: len(c.maintenance_due()),
        attributes=lambda c: {
            "entries": [
                {"item": m["item"], "name": m["name"], "date": m["scheduled"]}
                for m in c.maintenance_due()[:20]
            ]
        },
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(HomeboxSensor(entry, d) for d in SENSORS)
    _async_device_sensors(hass, entry, async_add_entities)


def _attribute(coordinator: HomeboxCoordinator, item: dict[str, Any], name: str) -> Any:
    """One attribute of an item, or None if it has no value."""
    if name in item["attributes"]:
        return item["attributes"][name]
    if name not in BUILTIN_ATTRIBUTES:
        return None
    if name == "Location":
        return next(
            (
                loc["path"]
                for loc in coordinator.data["locations"]
                if loc["id"] == item["location_id"]
            ),
            None,
        )
    if name == "Next maintenance":
        due = [
            m["scheduled"]
            for m in coordinator.data["maintenance"]
            if m["item_id"] == item["id"] and m["scheduled"] and not m["completed"]
        ]
        return date.fromisoformat(min(due)) if due else None
    if name == "Warranty ends":
        return item["warranty"] and date.fromisoformat(item["warranty"])
    if name == "Bought on":
        return item["purchased"] and date.fromisoformat(item["purchased"])
    if name == "Bought from":
        return item["purchased_from"] or None
    return item["price"] or None


@callback
def _async_device_sensors(
    hass: HomeAssistant,
    entry: HomeboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Keep a sensor per chosen attribute on each linked device's page."""
    coordinator = entry.runtime_data
    prefix = f"{entry.unique_id}_item_"
    added: dict[str, str] = {}  # unique id -> device id

    @callback
    def update() -> None:
        chosen = coordinator.option(OPT_DEVICE_ATTRIBUTES)
        devices = dr.async_get(hass)
        wanted = {}
        for item in coordinator.data["items"]:
            if not (device := devices.async_get(item["device_id"] or "")):
                continue
            for name in chosen:
                if _attribute(coordinator, item, name) is not None:
                    wanted[f"{prefix}{item['id']}_{name}"] = (item["id"], name, device)

        # Remove what is no longer chosen, filled in or linked
        registry = er.async_get(hass)
        for found in er.async_entries_for_config_entry(registry, entry.entry_id):
            unique_id = found.unique_id
            if unique_id.startswith(prefix) and (
                unique_id not in wanted or found.device_id != wanted[unique_id][2].id
            ):
                registry.async_remove(found.entity_id)
                added.pop(unique_id, None)
        for unique_id in [u for u in added if u not in wanted]:
            del added[unique_id]

        new = []
        for unique_id, (item_id, name, device) in wanted.items():
            if added.get(unique_id) != device.id:
                added[unique_id] = device.id
                new.append(
                    HomeboxDeviceSensor(coordinator, unique_id, item_id, name, device)
                )
        if new:
            async_add_entities(new)

    entry.async_on_unload(coordinator.async_add_listener(update))
    update()


class HomeboxDeviceSensor(CoordinatorEntity[HomeboxCoordinator], SensorEntity):
    """A Homebox attribute, shown on the page of the device the item is linked to."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: HomeboxCoordinator,
        unique_id: str,
        item_id: str,
        name: str,
        device: dr.DeviceEntry,
    ) -> None:
        super().__init__(coordinator)
        self.device_entry = device  # another integration's device, joined as is
        self._item_id = item_id
        self._name = name
        self._attr_unique_id = unique_id
        self._attr_name = name
        if name == "Price":
            self._attr_device_class = SensorDeviceClass.MONETARY
            self._attr_native_unit_of_measurement = coordinator.data["currency"]
        elif name in ("Next maintenance", "Warranty ends", "Bought on"):
            self._attr_device_class = SensorDeviceClass.DATE

    @property
    def native_value(self) -> Any:
        item = next(
            (i for i in self.coordinator.data["items"] if i["id"] == self._item_id),
            None,
        )
        if item is None:
            return None
        value = _attribute(self.coordinator, item, self._name)
        return value[:255] if isinstance(value, str) else value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self._name != "Power or battery type":
            return None
        return _battery_attributes(self.native_value)


class HomeboxSensor(CoordinatorEntity[HomeboxCoordinator], SensorEntity):
    _attr_has_entity_name = True
    entity_description: HomeboxSensorDescription

    def __init__(
        self, entry: HomeboxConfigEntry, description: HomeboxSensorDescription
    ) -> None:
        super().__init__(entry.runtime_data)
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{entry.unique_id}_{description.key}"
        self._attr_device_info = device_info(entry)

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.coordinator)

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self.device_class is SensorDeviceClass.MONETARY:
            return self.coordinator.data["currency"]
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attributes is None:
            return None
        return self.entity_description.attributes(self.coordinator)
