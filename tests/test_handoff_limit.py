from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

MEMBER = {"X-Member-Id": "3a0d6a52-0000-4000-8000-000000000001"}
PAYLOAD = {"source": "faq", "category": "报名", "content": "报名页面打不开，麻烦协助。"}


def _create(client, **overrides):
    body = {**PAYLOAD, **overrides}
    return client.post("/api/mini/support/handoffs", headers=MEMBER, json=body)


def test_fourth_open_handoff(client):
    from app.db import SessionLocal
    from app.mini.support.service import close_handoff

    created_ids = []
    for index in range(3):
        response = _create(client, content=f"问题 {index}")
        assert response.status_code == 201, response.text
        created_ids.append(response.json()["id"])

    with SessionLocal() as session:
        close_handoff(session, uuid.UUID(created_ids[0]))
        session.commit()

    first_extra = _create(client, content="补充问题一")
    second_extra = _create(client, content="补充问题二")
    created = int(first_extra.status_code == 201)
    rejected = int(second_extra.status_code == 409)
    code = second_extra.json().get("error_code") if rejected else None
    print(f"created={created} rejected={rejected} code={code}")
    assert created == 1
    assert rejected == 1
    assert code == "TOO_MANY_OPEN_HANDOFFS"
