"""Schema-level checks for the platform-wide hard requirements."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal

UNIFIED = {"id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at"}
ORG = uuid.UUID("00000000-0000-0000-0000-000000000001")
SITE = uuid.UUID("00000000-0000-0000-0000-000000000002")


def test_business_tables_have_unified_columns(clean_db):
    with SessionLocal() as session:
        for table in ("support_handoffs", "support_handoff_messages"):
            columns = {
                row[0]
                for row in session.execute(
                    text("SELECT column_name FROM information_schema.columns WHERE table_name = :table"),
                    {"table": table},
                )
            }
            assert UNIFIED <= columns, (table, UNIFIED - columns)


def _insert_handoff(session, content: str, image_keys: list[str]) -> None:
    session.execute(
        text(
            "INSERT INTO support_handoffs "
            "(id, org_id, site_id, member_id, source, content, image_keys, status) "
            "VALUES (:id, :org, :site, :member, 'manual', :content, CAST(:images AS jsonb), 'queued')"
        ),
        {
            "id": uuid.uuid4(),
            "org": ORG,
            "site": SITE,
            "member": uuid.uuid4(),
            "content": content,
            "images": json.dumps(image_keys),
        },
    )


def test_content_length_limit_is_enforced(clean_db):
    with SessionLocal() as session:
        _insert_handoff(session, "x" * 500, [])
        with pytest.raises(IntegrityError):
            _insert_handoff(session, "x" * 501, [])
        session.rollback()


def test_image_keys_limit_is_enforced(clean_db):
    with SessionLocal() as session:
        _insert_handoff(session, "ok", ["a", "b", "c"])
        with pytest.raises(IntegrityError):
            _insert_handoff(session, "ok", ["a", "b", "c", "d"])
        session.rollback()


def test_status_and_source_enums_are_enforced(clean_db):
    with SessionLocal() as session:
        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO support_handoffs "
                    "(id, org_id, site_id, member_id, source, content, image_keys, status) "
                    "VALUES (:id, :org, :site, :member, 'unknown', 'x', '[]', 'queued')"
                ),
                {"id": uuid.uuid4(), "org": ORG, "site": SITE, "member": uuid.uuid4()},
            )
        session.rollback()
        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO support_handoffs "
                    "(id, org_id, site_id, member_id, source, content, image_keys, status) "
                    "VALUES (:id, :org, :site, :member, 'manual', 'x', '[]', 'unknown')"
                ),
                {"id": uuid.uuid4(), "org": ORG, "site": SITE, "member": uuid.uuid4()},
            )
        session.rollback()
