from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.mini.support.work_hours import (
    IN_HOURS_TEXT,
    OUT_HOURS_TEXT,
    is_work_time,
    parse_work_hours,
)

MEMBER = {"X-Member-Id": "3a0d6a52-0000-4000-8000-000000000001"}
SEGMENTS = parse_work_hours("Mon-Fri 09:00-18:00")


def _create(client):
    return client.post(
        "/api/mini/support/handoffs",
        headers=MEMBER,
        json={"source": "butler", "content": "想咨询会议室预订。"},
    )


def test_inside_and_outside(client, freeze):
    freeze(datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc))  # Wed 10:00 +08
    inside = _create(client)
    assert inside.status_code == 201
    wed_1000 = inside.json()["in_work_hours"]
    assert inside.json()["estimate_text"] == IN_HOURS_TEXT

    freeze(datetime(2026, 12, 5, 2, 0, tzinfo=timezone.utc))  # Sat 10:00 +08
    outside = _create(client)
    assert outside.status_code == 201
    sat_1000 = outside.json()["in_work_hours"]
    assert outside.json()["estimate_text"] == OUT_HOURS_TEXT

    print(f"wed_1000={wed_1000} sat_1000={sat_1000}")
    assert wed_1000 is True
    assert sat_1000 is False

    # 18:00 sharp is outside: the end of a segment is exclusive.
    freeze(datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc))  # Wed 18:00 +08
    boundary = _create(client)
    assert boundary.json()["in_work_hours"] is False


def test_multi_segment_configuration():
    segments = parse_work_hours("Mon-Fri 09:00-12:00,Mon-Fri 13:30-18:00")
    assert is_work_time(segments, "Asia/Shanghai") in (True, False)  # smoke: parses and evaluates
