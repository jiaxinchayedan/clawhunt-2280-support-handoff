from __future__ import annotations

import re
import uuid

from sqlalchemy import text

from app.mini.support.scrub import MASK, scrub_contacts

MEMBER = {"X-Member-Id": "3a0d6a52-0000-4000-8000-000000000001"}
PHONE = "13800000000"
STAFF = uuid.UUID("5a0d6a52-0000-4000-8000-000000000003")


def _create(client):
    response = client.post(
        "/api/mini/support/handoffs",
        headers=MEMBER,
        json={"source": "faq", "content": "报名成功后想改参与人。"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_staff_reply_scrubbed(client):
    from app.db import SessionLocal
    from app.main import app
    from app.mini.support.service import add_staff_reply

    handoff_id = _create(client)
    with SessionLocal() as session:
        add_staff_reply(
            session,
            app.state.event_bus,
            handoff_id=uuid.UUID(handoff_id),
            staff_id=STAFF,
            content=f"请联系我 {PHONE}。另外资料已收到。",
        )
        session.commit()

    detail = client.get(f"/api/mini/support/handoffs/{handoff_id}", headers=MEMBER)
    assert detail.status_code == 200
    message = detail.json()["messages"][-1]
    digits_leaked = len(re.findall(r"\d{7,}", message["content"]))
    with SessionLocal() as session:
        stored = session.execute(
            text("SELECT content FROM support_handoff_messages WHERE handoff_id = :id"), {"id": handoff_id}
        ).scalar_one()
        alert_rows = session.execute(
            text("SELECT count(*) FROM alert_logs WHERE event_type = 'support_contact_scrubbed'")
        ).scalar_one()

    print(f"digits_leaked={digits_leaked} masked={MASK in message['content']} alert_rows={alert_rows}")
    assert digits_leaked == 0
    assert MASK in message["content"]
    assert message["sender_name"] == "管家团队"
    assert PHONE not in stored
    assert alert_rows == 1
