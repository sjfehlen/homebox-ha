"""Scheduled maintenance and warranty end dates as a calendar."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .coordinator import HomeboxConfigEntry, HomeboxCoordinator, device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([HomeboxCalendar(entry)])


def _event(day: str, summary: str, uid: str, description: str = "") -> CalendarEvent:
    start = date.fromisoformat(day)
    return CalendarEvent(
        start=start,
        end=start + timedelta(days=1),
        summary=summary,
        description=description,
        uid=uid,
    )


class HomeboxCalendar(CoordinatorEntity[HomeboxCoordinator], CalendarEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "upkeep"

    def __init__(self, entry: HomeboxConfigEntry) -> None:
        super().__init__(entry.runtime_data)
        self._attr_unique_id = f"{entry.unique_id}_upkeep"
        self._attr_device_info = device_info(entry)

    def _events(self) -> list[CalendarEvent]:
        data = self.coordinator.data
        events = [
            _event(
                m["scheduled"],
                f"{m['name']}: {m['item']}",
                m["id"],
                m["description"],
            )
            for m in data["maintenance"]
            if m["scheduled"] and not m["completed"]
        ]
        events += [
            _event(i["warranty"], f"Warranty ends: {i['name']}", f"w{i['id']}")
            for i in data["items"]
            if i["warranty"] and not i["lifetime"]
        ]
        return sorted(events, key=lambda e: e.start)

    @property
    def event(self) -> CalendarEvent | None:
        today = dt_util.now().date()
        return next((e for e in self._events() if e.end > today), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        first, last = dt_util.as_local(start_date), dt_util.as_local(end_date)
        return [
            e
            for e in self._events()
            if e.end > first.date() and e.start <= last.date()
        ]
