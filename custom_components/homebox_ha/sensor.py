"""Totals and things needing attention."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import HomeboxConfigEntry, HomeboxCoordinator, device_info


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
