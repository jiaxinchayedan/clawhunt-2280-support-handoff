"""SUPPORT_WORK_HOURS parsing and in/out-of-hours judgement.

Accepted syntax: "Mon-Fri 09:00-18:00" or several comma separated segments,
e.g. "Mon-Fri 09:00-12:00,Mon-Fri 13:30-18:00,Sat 10:00-12:00".
Day names: Mon Tue Wed Thu Fri Sat Sun; ranges and single days are allowed.
The end time is exclusive: 18:00 is already outside working hours.
Invalid configuration raises at import time; the service must not start with a
silently degraded schedule.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import time
from zoneinfo import ZoneInfo

from app import clock

DAY_INDEX = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
SEGMENT_RE = re.compile(
    r"^(?P<start>[A-Z][a-z]{2})(?:-(?P<end>[A-Z][a-z]{2}))?\s+"
    r"(?P<from>\d{2}:\d{2})-(?P<to>\d{2}:\d{2})$"
)

IN_HOURS_TEXT = "预计 30 分钟内回复"
OUT_HOURS_TEXT = "将在下一个工作日回复"


@dataclass(frozen=True)
class Segment:
    weekdays: frozenset[int]
    start: time
    end: time


def _parse_time(value: str) -> time:
    hour, minute = value.split(":")
    hour_i, minute_i = int(hour), int(minute)
    if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
        raise ValueError(f"invalid time: {value}")
    return time(hour_i, minute_i)


def parse_work_hours(spec: str) -> tuple[Segment, ...]:
    segments: list[Segment] = []
    parts = spec.split(",")
    if any(not part.strip() for part in parts):
        raise ValueError("SUPPORT_WORK_HOURS contains an empty segment")
    for raw in parts:
        part = raw.strip()
        match = SEGMENT_RE.match(part)
        if not match:
            raise ValueError(f"invalid SUPPORT_WORK_HOURS segment: {part!r}")
        start_day = DAY_INDEX.get(match.group("start"))
        end_day = DAY_INDEX.get(match.group("end") or match.group("start"))
        if start_day is None or end_day is None or start_day > end_day:
            raise ValueError(f"invalid weekday range: {part!r}")
        start_time = _parse_time(match.group("from"))
        end_time = _parse_time(match.group("to"))
        if start_time >= end_time:
            raise ValueError(f"segment end must be after start: {part!r}")
        weekdays = frozenset(
            day % 7 for day in range(start_day, end_day + 1)
        )
        segments.append(Segment(weekdays=weekdays, start=start_time, end=end_time))
    if not segments:
        raise ValueError("SUPPORT_WORK_HOURS is empty")
    return tuple(segments)


def is_work_time(segments: tuple[Segment, ...], tz_name: str) -> bool:
    local = clock.local_now(tz_name)
    weekday = local.weekday()
    current = local.time().replace(tzinfo=None)
    return any(weekday in seg.weekdays and seg.start <= current < seg.end for seg in segments)


def estimate_text(in_work_hours: bool) -> str:
    return IN_HOURS_TEXT if in_work_hours else OUT_HOURS_TEXT


def parse_timezone(tz_name: str) -> ZoneInfo:
    return ZoneInfo(tz_name)
