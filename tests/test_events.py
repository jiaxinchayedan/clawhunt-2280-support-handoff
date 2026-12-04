from __future__ import annotations

import uuid

MEMBER = {"X-Member-Id": "3a0d6a52-0000-4000-8000-000000000001"}
STAFF = uuid.UUID("5a0d6a52-0000-4000-8000-000000000003")


def test_handoff_created_and_replied_events(client):
    from app.db import SessionLocal
    from app.main import app
    from app.mini.support.service import add_staff_reply

    response = client.post(
        "/api/mini/support/handoffs",
        headers=MEMBER,
        json={"source": "butler", "category": "资源对接", "content": "想对接一家渠道商。"},
    )
    assert response.status_code == 201
    handoff_id = response.json()["id"]

    created_events = app.state.event_bus.of_type("support.handoff_created")
    assert len(created_events) == 1
    assert created_events[0].payload["handoff_id"] == handoff_id
    assert created_events[0].payload["member_id"] == MEMBER["X-Member-Id"]
    assert created_events[0].payload["source"] == "butler"

    with SessionLocal() as session:
        add_staff_reply(
            session,
            app.state.event_bus,
            handoff_id=uuid.UUID(handoff_id),
            staff_id=STAFF,
            content="已为您匹配两家候选，稍后电话沟通。",
            staff_display_name="小林",
        )
        session.commit()

    replied_events = app.state.event_bus.of_type("support.replied")
    assert len(replied_events) == 1
    assert replied_events[0].payload["handoff_id"] == handoff_id
    assert replied_events[0].payload["staff_id"] == str(STAFF)

    detail = client.get(f"/api/mini/support/handoffs/{handoff_id}", headers=MEMBER)
    message = detail.json()["messages"][-1]
    assert message["sender_name"] == "小林"
    assert str(STAFF) not in detail.text


def test_member_append_moves_replied_back_to_in_progress(client, freeze):
    from datetime import datetime, timezone

    from app.db import SessionLocal
    from app.main import app
    from app.mini.support.service import add_staff_reply

    freeze(datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc))
    handoff_id = client.post(
        "/api/mini/support/handoffs",
        headers=MEMBER,
        json={"source": "faq", "content": "问题描述"},
    ).json()["id"]

    with SessionLocal() as session:
        add_staff_reply(
            session,
            app.state.event_bus,
            handoff_id=uuid.UUID(handoff_id),
            staff_id=STAFF,
            content="已处理，请查收。",
        )
        session.commit()

    detail = client.get(f"/api/mini/support/handoffs/{handoff_id}", headers=MEMBER).json()
    first_reply_at = detail["first_reply_at"]
    assert detail["status"] == "replied"
    assert first_reply_at is not None

    appended = client.post(
        f"/api/mini/support/handoffs/{handoff_id}/messages",
        headers=MEMBER,
        json={"content": "还有一个补充问题"},
    )
    assert appended.status_code == 201

    after = client.get(f"/api/mini/support/handoffs/{handoff_id}", headers=MEMBER).json()
    assert after["status"] == "in_progress"
    assert after["first_reply_at"] == first_reply_at
