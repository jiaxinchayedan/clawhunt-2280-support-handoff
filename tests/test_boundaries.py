"""Boundary and concurrency tests kept separate so each promised evidence
command keeps its expected count (limit=1, work hours=2, access=1, scrub=1)."""

from __future__ import annotations

import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from sqlalchemy import text

from app.mini.support.scrub import MASK, scrub_contacts
from app.mini.support.work_hours import is_work_time, parse_work_hours

MEMBER = {"X-Member-Id": "3a0d6a52-0000-4000-8000-000000000001"}
OTHER = {"X-Member-Id": "4a0d6a52-0000-4000-8000-000000000002"}
PHONE = "13800000000"
STAFF = uuid.UUID("5a0d6a52-0000-4000-8000-000000000003")


def _create(client, content="咨询活动安排。"):
    response = client.post(
        "/api/mini/support/handoffs",
        headers=MEMBER,
        json={"source": "manual", "content": content},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_concurrent_third_and_fourth_only_one_wins(client):
    from app.db import SessionLocal
    from app.main import app
    from app.mini.support.service import create_handoff

    for index in range(2):
        _create(client, content=f"占位 {index}")

    barrier = threading.Barrier(2)
    results: list[str] = []

    def attempt(label: str) -> None:
        with SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                create_handoff(
                    session,
                    app.state.event_bus,
                    member_id=uuid.UUID(MEMBER["X-Member-Id"]),
                    source="manual",
                    source_ref=None,
                    category=None,
                    content=f"并发 {label}",
                    image_keys=[],
                    org_id=uuid.UUID(app.state.settings.org_id),
                    site_id=uuid.UUID(app.state.settings.site_id),
                    max_open=3,
                    timezone_name=app.state.settings.timezone,
                    segments=app.state.work_segments,
                )
                session.commit()
                results.append("ok")
            except Exception as exc:  # ApiError with 409 expected
                session.rollback()
                results.append(getattr(exc, "error_code", type(exc).__name__))

    with ThreadPoolExecutor(max_workers=2) as pool:
        pool.submit(attempt, "A")
        pool.submit(attempt, "B")

    assert sorted(results) == ["TOO_MANY_OPEN_HANDOFFS", "ok"]


def test_invalid_configuration_fails_fast():
    for bad in ("", "Mon-Fri", "Mon-Fri 9:00-18:00", "Mon-Fri 18:00-09:00", "Funday 09:00-18:00"):
        with pytest.raises(ValueError):
            parse_work_hours(bad)


def test_soft_deleted_is_404(client):
    from sqlalchemy import text

    from app.db import SessionLocal

    handoff_id = _create(client, content="待删除的请求")
    with SessionLocal() as session:
        session.execute(
            text("UPDATE support_handoffs SET deleted_at = now() WHERE id = :id"), {"id": handoff_id}
        )
        session.commit()

    response = client.get(f"/api/mini/support/handoffs/{handoff_id}", headers=MEMBER)
    assert response.status_code == 404


def test_list_scoped_to_member_and_status(client):
    first = _create(client, content="第一条")
    _create(client, content="第二条")

    listing = client.get("/api/mini/support/handoffs", headers=MEMBER)
    assert listing.status_code == 200
    assert len(listing.json()["items"]) == 2

    filtered = client.get("/api/mini/support/handoffs", params={"status": "queued"}, headers=MEMBER)
    assert len(filtered.json()["items"]) == 2

    other = client.get("/api/mini/support/handoffs", headers=OTHER)
    assert other.json()["items"] == []

    bad = client.get("/api/mini/support/handoffs", params={"status": "unknown"}, headers=MEMBER)
    assert bad.status_code == 422
    assert bad.json()["error_code"] == "INVALID_STATUS"

    detail = client.get(f"/api/mini/support/handoffs/{first}", headers=MEMBER)
    assert detail.status_code == 200
    assert detail.json()["messages"] == []


def test_partial_mask_is_not_kept():
    cleaned, hits = scrub_contacts(f"我的手机是{PHONE}，随时联系。")
    assert cleaned == f"我的手机是{MASK}，随时联系。"
    assert PHONE not in cleaned
    assert hits == ["phone"]


def test_email_and_wechat_masked_at_sentence_level():
    text_value = "邮箱是 service@example.com。微信 wxid_abc12345。其余内容保留。"
    cleaned, hits = scrub_contacts(text_value)
    assert "service@example.com" not in cleaned
    assert "wxid_abc12345" not in cleaned
    assert cleaned == f"邮箱是 {MASK}。微信 {MASK}。其余内容保留。"
    assert set(hits) == {"email", "wechat"}


def test_match_inside_text_is_replaced_in_place():
    cleaned, hits = scrub_contacts(f"电话{PHONE}")
    assert cleaned == f"电话{MASK}"
    assert hits == ["phone"]


def test_foreign_or_malformed_id_returns_404_before_body_validation(client):
    handoff_id = _create(client, content="归属校验顺序")
    foreign = client.post(
        f"/api/mini/support/handoffs/{handoff_id}/messages",
        headers=OTHER,
        json={"content": "x" * 600},
    )
    assert foreign.status_code == 404
    assert foreign.json()["error_code"] == "HANDOFF_NOT_FOUND"

    malformed = client.get("/api/mini/support/handoffs/not-a-uuid", headers=MEMBER)
    assert malformed.status_code == 404
    assert malformed.json()["error_code"] == "HANDOFF_NOT_FOUND"


def test_formatted_phone_variants_replaced():
    for value in ("+86 138 0000 0000", "138-0000-0000", "+8613800000000"):
        cleaned, hits = scrub_contacts(f"联系电话 {value}，欢迎咨询。")
        assert value not in cleaned
        assert MASK in cleaned
        assert "欢迎咨询" in cleaned
        assert hits == ["phone"]
