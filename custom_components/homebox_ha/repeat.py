"""Schedule the next maintenance entry when a repeating one is completed.

Homebox has no repeat setting, so the interval is read from the description.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

_PATTERN = re.compile(
    r"\brepeats every (?:(\d{1,3}) )?(day|week|month|year)s?\b", re.IGNORECASE
)


def next_date(description: str | None, done: date) -> date | None:
    """When the next one is due, or None if the description asks for no repeat."""
    match = _PATTERN.search(description or "")
    if not match:
        return None
    count, unit = int(match[1] or 1), match[2].lower()
    if not count:
        return None
    if unit in ("day", "week"):
        return done + timedelta(days=count * (7 if unit == "week" else 1))
    months = done.month - 1 + count * (12 if unit == "year" else 1)
    year, month = done.year + months // 12, months % 12 + 1
    # A month after January 31 is the last day of February
    return date(year, month, min(done.day, calendar.monthrange(year, month)[1]))
