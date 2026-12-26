"""Diagnostics: counts only, so nothing about the inventory leaves the house."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import HomeboxConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HomeboxConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "options": {k: v for k, v in entry.options.items() if k != "ignored_devices"},
        "last_update_success": coordinator.last_update_success,
        "counts": {
            key: len(coordinator.data[key])
            for key in ("items", "locations", "tags", "maintenance")
        },
        "linked_devices": sum(bool(i["device_id"]) for i in coordinator.data["items"]),
    }
