from __future__ import annotations

import uuid

MEMBER = {"X-Member-Id": "3a0d6a52-0000-4000-8000-000000000001"}
OTHER = {"X-Member-Id": "4a0d6a52-0000-4000-8000-000000000002"}


def _create(client, content="咨询活动安排。"):
    response = client.post(
        "/api/mini/support/handoffs",
        headers=MEMBER,
        json={"source": "manual", "content": content},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_closed_and_foreign(client):
    from app.db import SessionLocal
    from app.mini.support.service import close_handoff

    handoff_id = _create(client)

    with SessionLocal() as session:
        close_handoff(session, uuid.UUID(handoff_id))
        session.commit()

    closed = client.post(
        f"/api/mini/support/handoffs/{handoff_id}/messages",
        headers=MEMBER,
        json={"content": "还想补充一句"},
    )
    assert closed.status_code == 409
    assert closed.json()["error_code"] == "HANDOFF_CLOSED"

    foreign = client.get(f"/api/mini/support/handoffs/{handoff_id}", headers=OTHER)
    assert foreign.status_code == 404
    assert foreign.json()["error_code"] == "HANDOFF_NOT_FOUND"
