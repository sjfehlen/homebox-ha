"""Work out what a scanned barcode or QR code refers to.

Everything is matched against what Homebox already holds. Codes are never sent
anywhere else.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

# The pages Homebox's own labels, and this integration's, point at
LABEL_PATH = re.compile(r"/(item|location|entity|a|assets)/([^/]+)(?=/|$)")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# 000-042 as Homebox prints it, or typed without the dash and zeros
ASSET = re.compile(r"#?(\d{3}-\d{3,}|\d{1,6})")


def asset_id(text: str) -> str | None:
    """A code as Homebox writes asset IDs, if it could be one."""
    if not (match := ASSET.fullmatch(text)):
        return None
    number = int(match[1].replace("-", ""))
    if not number:
        return None
    digits = f"{number:06d}"
    return f"{digits[:3]}-{digits[3:]}"


def parse_label(code: str) -> tuple[str, str] | None:
    """The kind and id in a label's address, whatever server it names."""
    if not code.lower().startswith(("http://", "https://", "/")):
        return None
    try:
        path = urlsplit(code).path
    except ValueError:
        return None
    if not (match := LABEL_PATH.search(path)):
        return None
    page, value = match[1], match[2]
    if page in ("a", "assets"):
        found = asset_id(value)
        return ("asset", found) if found else None
    value = value.lower()
    return ("entity", value) if UUID.fullmatch(value) else None


def _key(value: str) -> str:
    value = value.strip().casefold()
    # A UPC-A is the same number as the EAN-13 with a zero in front
    if len(value) == 13 and value.isdigit() and value[0] == "0":
        return value[1:]
    return value


def find(data: dict[str, Any], code: str) -> list[dict[str, str]]:
    """The items or location a code stands for, as {kind, id}."""
    items = data["items"] + data["archived"]

    def hits(test) -> list[dict[str, str]]:
        return [{"kind": "item", "id": i["id"]} for i in items if test(i)]

    if label := parse_label(code):
        kind, value = label
        if kind == "asset":
            return hits(lambda i: i["asset_id"] == value)
        if any(loc["id"] == value for loc in data["locations"]):
            return [{"kind": "location", "id": value}]
        return hits(lambda i: i["id"] == value)

    if not (wanted := _key(code)):
        return []
    found = hits(lambda i: wanted in map(_key, [i["serial"], *i["codes"]]))
    if not found and (asset := asset_id(code.strip())):
        found = hits(lambda i: i["asset_id"] == asset)
    return found
