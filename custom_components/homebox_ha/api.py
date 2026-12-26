"""A small async client for the Homebox API (0.27 and later)."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

PAGE_SIZE = 200

# Everything a PUT replaces; whatever is left out of it gets blanked
UPDATE_KEYS = (
    "id", "name", "description", "quantity", "insured", "archived", "assetId",
    "serialNumber", "modelNumber", "manufacturer", "lifetimeWarranty",
    "warrantyExpires", "warrantyDetails", "purchaseDate", "purchaseFrom",
    "purchasePrice", "soldDate", "soldTo", "soldPrice", "soldNotes", "notes",
    "syncChildEntityLocations", "fields",
)


class HomeboxError(Exception):
    """Homebox could not do what was asked."""

    key = "unknown"


class CannotConnect(HomeboxError):
    key = "cannot_connect"


class InvalidAuth(HomeboxError):
    key = "invalid_auth"


class HomeboxClient:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        api_key: str,
        collection: str | None = None,
    ) -> None:
        self._session = session
        self.url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        # Without this Homebox uses the user's default collection, which can change
        if collection:
            self._headers["X-Tenant"] = collection

    async def _request(
        self, method: str, path: str, *, raw: bool = False, **kwargs: Any
    ) -> Any:
        try:
            async with self._session.request(
                method,
                f"{self.url}/api/v1{path}",
                headers=self._headers,
                timeout=aiohttp.ClientTimeout(total=60),
                **kwargs,
            ) as response:
                if response.status == 401:
                    raise InvalidAuth("Homebox rejected the API key")
                if response.status >= 400:
                    text = (await response.text())[:200]
                    raise HomeboxError(f"Homebox said {response.status}: {text}")
                if raw:
                    return await response.read(), response.content_type
                if response.status == 204:
                    return None
                return await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise CannotConnect(f"Could not reach Homebox: {err}") from err

    async def group(self) -> dict[str, Any]:
        return await self._request("GET", "/groups")

    async def collections(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/groups/all")

    async def statistics(self) -> dict[str, Any]:
        return await self._request("GET", "/groups/statistics")

    async def tags(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/tags")

    async def create_tag(self, name: str, **extra: Any) -> dict[str, Any]:
        return await self._request("POST", "/tags", json={"name": name, **extra})

    async def update_tag(self, tag_id: str, tag: dict[str, Any]) -> None:
        await self._request("PUT", f"/tags/{tag_id}", json={**tag, "id": tag_id})

    async def delete_tag(self, tag_id: str) -> None:
        await self._request("DELETE", f"/tags/{tag_id}")

    async def locations(self) -> list[dict[str, Any]]:
        result = await self._request(
            "GET", "/entities", params={"isLocation": "true"}
        )
        return result["items"]

    async def delete_entity(self, entity_id: str) -> None:
        await self._request("DELETE", f"/entities/{entity_id}")

    async def delete_maintenance(self, entry_id: str) -> None:
        await self._request("DELETE", f"/maintenance/{entry_id}")

    async def qrcode(self, data: str) -> tuple[bytes, str]:
        return await self._request("GET", "/qrcode", params={"data": data}, raw=True)

    async def update_attachment(
        self, item_id: str, attachment_id: str, values: dict[str, Any]
    ) -> None:
        await self._request(
            "PUT", f"/entities/{item_id}/attachments/{attachment_id}", json=values
        )

    async def delete_attachment(self, item_id: str, attachment_id: str) -> None:
        await self._request(
            "DELETE", f"/entities/{item_id}/attachments/{attachment_id}"
        )

    async def add_link(self, item_id: str, url: str, title: str, kind: str) -> None:
        await self._request(
            "POST",
            f"/entities/{item_id}/attachments/external",
            json={
                "source_type": "link",
                "external_id": url,
                "title": title,
                "attachment_type": kind,
            },
        )

    async def entity_types(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/entity-types")

    async def tree(self) -> list[dict[str, Any]]:
        return await self._request(
            "GET", "/entities/tree", params={"withItems": "false"}
        )

    async def items(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            result = await self._request(
                "GET", "/entities", params={
                    "page": page,
                    "pageSize": PAGE_SIZE,
                    "includeArchived": "true",
                },
            )
            items.extend(result["items"])
            if not result["items"] or len(items) >= result["total"]:
                return items
            page += 1

    async def item(self, item_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/entities/{item_id}")

    async def details(self, ids: list[str]) -> list[dict[str, Any]]:
        limit = asyncio.Semaphore(8)

        async def one(item_id: str) -> dict[str, Any]:
            async with limit:
                return await self.item(item_id)

        return await asyncio.gather(*(one(i) for i in ids))

    async def _type_id(self, is_location: bool) -> str:
        kinds = [
            k for k in await self.entity_types() if k["isLocation"] == is_location
        ]
        # Homebox's own "Item" and "Location" first, however many types there are
        plain = "location" if is_location else "item"
        kinds.sort(key=lambda k: k["name"].casefold() != plain)
        if kinds:
            return kinds[0]["id"]
        raise HomeboxError("Homebox has no entity type for that")

    async def create_location(
        self, name: str, parent_id: str | None = None, type_id: str | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/entities",
            json={
                "name": name,
                "quantity": 1,
                "entityTypeId": type_id or await self._type_id(True),
                **({"parentId": parent_id} if parent_id else {}),
            },
        )

    async def _template_fields(self, type_id: str) -> list[dict[str, Any]]:
        for kind in await self.entity_types():
            if kind["id"] == type_id and kind.get("defaultTemplateId"):
                template = await self._request(
                    "GET", f"/templates/{kind['defaultTemplateId']}"
                )
                return [
                    {k: v for k, v in f.items() if k not in ("id", "timeValue")}
                    for f in template.get("fields") or []
                ]
        return []

    async def create_item(
        self, name: str, location_id: str | None, changes: dict[str, Any]
    ) -> str:
        body: dict[str, Any] = {
            "name": name,
            "quantity": changes.get("quantity", 1),
            "entityTypeId": changes.get("entityTypeId") or await self._type_id(False),
            "tagIds": changes.get("tagIds", []),
        }
        if location_id:
            body["parentId"] = location_id
        # The web form copies a type's template fields; the API leaves that to us
        template = await self._template_fields(body["entityTypeId"])
        if template:
            own = changes.get("fields", [])
            names = {f["name"] for f in own}
            changes = {
                **changes,
                "fields": [f for f in template if f["name"] not in names] + own,
            }
        item_id = (await self._request("POST", "/entities", json=body))["id"]
        try:
            await self.update_item(item_id, changes)
        except HomeboxError:
            # Only ever removes the half-made item from the line above
            await self._request("DELETE", f"/entities/{item_id}")
            raise
        return item_id

    async def update_item(self, item_id: str, changes: dict[str, Any]) -> None:
        """Change some things about an item and leave the rest as it was."""
        current = await self.item(item_id)
        body = {k: current[k] for k in UPDATE_KEYS if k in current}
        body["tagIds"] = [tag["id"] for tag in current.get("tags") or []]
        body["entityTypeId"] = current["entityType"]["id"]
        parent = current.get("parent")
        if parent:
            body["parentId"] = parent["id"]
        if current.get("locationId"):
            body["locationId"] = current["locationId"]

        changes = dict(changes)
        # An empty parent means "move to the top level"
        if "parentId" in changes and not changes["parentId"]:
            del changes["parentId"]
            body.pop("parentId", None)
        if location := changes.pop("locationId", None):
            # An item inside another item keeps that parent
            inside_item = parent and not (parent.get("entityType") or {}).get(
                "isLocation", True
            )
            body["locationId" if inside_item else "parentId"] = location
        body.update(changes)
        await self._request("PUT", f"/entities/{item_id}", json=body)

    async def maintenance(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/maintenance", params={"status": "both"})

    async def add_maintenance(self, item_id: str, entry: dict[str, Any]) -> None:
        await self._request("POST", f"/entities/{item_id}/maintenance", json=entry)

    async def update_maintenance(self, entry_id: str, entry: dict[str, Any]) -> None:
        await self._request("PUT", f"/maintenance/{entry_id}", json=entry)

    async def attachment(self, item_id: str, attachment_id: str) -> tuple[bytes, str]:
        return await self._request(
            "GET", f"/entities/{item_id}/attachments/{attachment_id}", raw=True
        )

    async def upload(
        self,
        item_id: str,
        filename: str,
        data: bytes,
        content_type: str,
        kind: str,
    ) -> None:
        form = aiohttp.FormData()
        form.add_field("file", data, filename=filename, content_type=content_type)
        form.add_field("type", kind)
        form.add_field("name", filename)
        await self._request("POST", f"/entities/{item_id}/attachments", data=form)
