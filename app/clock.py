"""Single time source; tests freeze time by monkeypatching now_utc."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def local_now(tz_name: str) -> datetime:
    return now_utc().astimezone(ZoneInfo(tz_name))
