"""Holds the latest snapshot of one Homebox collection."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import HomeboxClient, HomeboxError, InvalidAuth
from .const import (
    CONF_URL,
    DEFAULTS,
    DOMAIN,
    LINK_FIELD,
    MAINTENANCE_SOON_DAYS,
    OPT_ALLOW_EDITS,
    OPT_LINK_URL,
    OPT_SCAN_INTERVAL,
    OPT_WARRANTY_DAYS,
)
from .repeat import next_date

_LOGGER = logging.getLogger(__name__)

type HomeboxConfigEntry = ConfigEntry[HomeboxCoordinator]


def parse_date(value: str | None) -> date | None:
    """Homebox sends "" or a year-one date for "not set"."""
    try:
        parsed = date.fromisoformat((value or "")[:10])
    except ValueError:
        return None
    return parsed if parsed.year > 1900 else None


def flatten_tree(
    nodes: list[dict[str, Any]], path: str = "", parent: str | None = None
) -> list[dict[str, Any]]:
    out = []
    for node in nodes or []:
        here = f"{path} / {node['name']}" if path else node["name"]
        out.append(
            {"id": node["id"], "name": node["name"], "path": here, "parent": parent}
        )
        out.extend(flatten_tree(node.get("children"), here, node["id"]))
    return out


def linked_device(detail: dict[str, Any]) -> str | None:
    for field in detail.get("fields") or []:
        if field["name"] == LINK_FIELD and field.get("textValue"):
            return field["textValue"]
    return None


def repeat_store(hass: HomeAssistant, entry: ConfigEntry) -> Store:
    """The repeating entries still to be done, kept over restarts."""
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.repeat")


def browser_url(entry: ConfigEntry) -> str:
    """The Homebox address for links people open.

    API calls always use the server address; this is only for browsers.
    """
    url = (entry.options.get(OPT_LINK_URL) or "").strip() or entry.data[CONF_URL]
    if "://" not in url:
        url = f"https://{url}"
    return url.rstrip("/")


def _codes(detail: dict[str, Any]) -> list[str]:
    """What the item's own custom fields say, for matching scanned codes."""
    codes = []
    for field in detail.get("fields") or []:
        if field["name"] == LINK_FIELD:
            continue
        if field.get("type") == "text" and field.get("textValue"):
            codes.append(field["textValue"])
        elif field.get("type") == "number" and field.get("numberValue"):
            codes.append(str(field["numberValue"]))
    return codes


def _attributes(detail: dict[str, Any]) -> dict[str, str | float]:
    """The item's own custom fields that have a value."""
    values: dict[str, str | float] = {}
    for field in detail.get("fields") or []:
        kind = field.get("type")
        if field["name"] == LINK_FIELD:
            continue
        if kind == "boolean":
            values[field["name"]] = "Yes" if field.get("booleanValue") else "No"
        elif kind == "number":
            values[field["name"]] = field.get("numberValue") or 0
        elif kind == "text" and field.get("textValue"):
            values[field["name"]] = field["textValue"]
    return values


def _entry(m: dict[str, Any]) -> dict[str, Any]:
    scheduled = parse_date(m.get("scheduledDate"))
    completed = parse_date(m.get("completedDate"))
    return {
        "id": m["id"],
        "item_id": m.get("itemID"),
        "item": m.get("itemName", ""),
        "name": m["name"],
        "description": m.get("description", ""),
        "cost": float(m.get("cost") or 0),
        "scheduled": scheduled and scheduled.isoformat(),
        "completed": completed and completed.isoformat(),
    }


def _item(detail: dict[str, Any]) -> dict[str, Any]:
    """The part of an item that lists and sensors need."""
    location = detail.get("location") or {}
    expires = parse_date(detail.get("warrantyExpires"))
    purchased = parse_date(detail.get("purchaseDate"))
    return {
        "id": detail["id"],
        "name": detail["name"],
        "quantity": detail.get("quantity", 1),
        "type_id": (detail.get("entityType") or {}).get("id"),
        "price": detail.get("purchasePrice") or 0,
        "insured": detail.get("insured", False),
        "location_id": location.get("id"),
        "tag_ids": [t["id"] for t in detail.get("tags") or []],
        "manufacturer": detail.get("manufacturer") or "",
        "model": detail.get("modelNumber") or "",
        "serial": detail.get("serialNumber") or "",
        "asset_id": detail.get("assetId") or "",
        "codes": _codes(detail),
        "attributes": _attributes(detail),
        "purchased": purchased.isoformat() if purchased else None,
        "purchased_from": detail.get("purchaseFrom") or "",
        "warranty": expires.isoformat() if expires else None,
        "lifetime": detail.get("lifetimeWarranty", False),
        "thumbnail": detail.get("thumbnailId") or detail.get("imageId"),
        "device_id": linked_device(detail),
        "updated": detail.get("updatedAt"),
        "archived": detail.get("archived", False),
    }


class HomeboxCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    config_entry: HomeboxConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: HomeboxConfigEntry, client: HomeboxClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"Homebox {entry.title}",
            update_interval=timedelta(minutes=self._option(entry, OPT_SCAN_INTERVAL)),
        )
        self.client = client
        self.follow_lock = asyncio.Lock()
        self._repeat_lock = asyncio.Lock()
        self._repeat_store = repeat_store(hass, entry)
        # Item details by id, fetched again only when Homebox says they changed
        self._cache: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _option(entry: ConfigEntry, key: str) -> Any:
        return entry.options.get(key, DEFAULTS[key])

    def option(self, key: str) -> Any:
        return self._option(self.config_entry, key)

    async def _async_update_data(self) -> dict[str, Any]:
        client = self.client
        try:
            group = await client.group()
            summaries = await client.items()
            stale = [
                s["id"]
                for s in summaries
                if self._cache.get(s["id"], {}).get("updated") != s["updatedAt"]
            ]
            for detail in await client.details(stale):
                self._cache[detail["id"]] = _item(detail)
            self._cache = {s["id"]: self._cache[s["id"]] for s in summaries}
            data = {
                "currency": group.get("currency") or "USD",
                # Archived items stay out of lists and totals but keep their links
                "items": [i for i in self._cache.values() if not i["archived"]],
                "archived": [i for i in self._cache.values() if i["archived"]],
                "locations": await self._locations(),
                "location_types": [
                    {"id": t["id"], "name": t["name"]}
                    for t in await client.entity_types()
                    if t["isLocation"]
                ],
                "tags": [
                    {
                        "id": t["id"],
                        "name": t["name"],
                        "color": t.get("color") or "",
                        "description": t.get("description") or "",
                        "icon": t.get("icon") or "",
                        "parentId": t.get("parentId"),
                    }
                    for t in await client.tags()
                ],
                "types": [
                    {"id": t["id"], "name": t["name"]}
                    for t in await client.entity_types()
                    if not t["isLocation"]
                ],
                "maintenance": await self._maintenance(),
            }
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except HomeboxError as err:
            raise UpdateFailed(str(err)) from err
        return data

    async def _maintenance(self) -> list[dict[str, Any]]:
        async with self._repeat_lock:
            entries = [_entry(m) for m in await self.client.maintenance()]
            if not self.option(OPT_ALLOW_EDITS):
                return entries
            waiting = set(await self._repeat_store.async_load() or [])
            # Only an entry seen unfinished repeats, so old history and
            # deleted entries never come back
            due = [e for e in entries if e["id"] in waiting and e["completed"]]
            open_names = {
                (e["item_id"], e["name"]) for e in entries if not e["completed"]
            }
            keep, added = set(), False
            for entry in due:
                when = next_date(
                    entry["description"], date.fromisoformat(entry["completed"])
                )
                if not when or (entry["item_id"], entry["name"]) in open_names:
                    continue
                try:
                    await self.client.add_maintenance(
                        entry["item_id"],
                        {
                            "name": entry["name"],
                            "description": entry["description"],
                            "scheduledDate": when.isoformat(),
                            "completedDate": "",
                            "cost": "0",
                        },
                    )
                    added = True
                except HomeboxError as err:
                    _LOGGER.warning("Could not repeat %s: %s", entry["name"], err)
                    keep.add(entry["id"])
            if added:
                entries = [_entry(m) for m in await self.client.maintenance()]
            keep |= {
                e["id"]
                for e in entries
                if not e["completed"]
                and next_date(e["description"], dt_util.now().date())
            }
            if keep != waiting:
                await self._repeat_store.async_save(sorted(keep))
            return entries

    async def _locations(self) -> list[dict[str, Any]]:
        types = {
            loc["id"]: (loc.get("entityType") or {}).get("id")
            for loc in await self.client.locations()
        }
        return [
            {**loc, "type_id": types.get(loc["id"])}
            for loc in flatten_tree(await self.client.tree())
        ]

    async def async_change(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """Run a client call that changes Homebox, then read it back."""
        try:
            result = await getattr(self.client, method)(*args, **kwargs)
        except InvalidAuth as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(str(err)) from err
        except HomeboxError as err:
            raise HomeAssistantError(str(err)) from err
        await self.async_refresh()
        return result

    # Views of the data shared by sensors, the calendar and the panel

    def warranties_expiring(self) -> list[dict[str, Any]]:
        today = dt_util.now().date()
        until = today + timedelta(days=self.option(OPT_WARRANTY_DAYS))
        return sorted(
            (
                i
                for i in self.data["items"]
                if i["warranty"]
                and not i["lifetime"]
                and today <= date.fromisoformat(i["warranty"]) <= until
            ),
            key=lambda i: i["warranty"],
        )

    def maintenance_due(self) -> list[dict[str, Any]]:
        until = dt_util.now().date() + timedelta(days=MAINTENANCE_SOON_DAYS)
        return sorted(
            (
                m
                for m in self.data["maintenance"]
                if m["scheduled"]
                and not m["completed"]
                and date.fromisoformat(m["scheduled"]) <= until
            ),
            key=lambda m: m["scheduled"],
        )


def device_info(entry: ConfigEntry) -> dict[str, Any]:
    return {
        "identifiers": {(DOMAIN, entry.unique_id)},
        "name": entry.title,
        "manufacturer": "Homebox",
        "configuration_url": browser_url(entry),
    }
