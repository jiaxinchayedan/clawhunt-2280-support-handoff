"""Support hand-off domain services."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import clock
from app.errors import ApiError
from app.mini.support.events import EventBus
from app.mini.support.scrub import scrub_contacts
from app.mini.support.work_hours import estimate_text, is_work_time
from app.models import (
    DEFAULT_STAFF_NAME,
    STATUSES,
    AlertLog,
    SupportHandoff,
    SupportHandoffMessage,
)


def _now() -> datetime:
    return clock.now_utc()


def _serialize_handoff(handoff: SupportHandoff, in_work_hours: bool | None = None) -> dict:
    payload = {
        "id": handoff.id,
        "source": handoff.source,
        "source_ref": handoff.source_ref,
        "category": handoff.category,
        "content": handoff.content,
        "image_keys": handoff.image_keys,
        "status": handoff.status,
        "created_at": handoff.created_at,
        "first_reply_at": handoff.first_reply_at,
        "closed_at": handoff.closed_at,
    }
    if in_work_hours is not None:
        payload["in_work_hours"] = in_work_hours
        payload["estimate_text"] = estimate_text(in_work_hours)
    return payload


def _serialize_message(message: SupportHandoffMessage) -> dict:
    content, _ = scrub_contacts(message.content)
    if message.sender_type == "staff":
        raw_name = message.sender_display_name or DEFAULT_STAFF_NAME
        sender_name, _ = scrub_contacts(raw_name)
    else:
        sender_name = None
    return {
        "id": message.id,
        "sender_type": message.sender_type,
        "sender_name": sender_name,
        "content": content,
        "created_at": message.created_at,
    }


def _open_count(db: Session, member_id: uuid.UUID) -> int:
    return int(
        db.execute(
            select(func.count(SupportHandoff.id)).where(
                SupportHandoff.member_id == member_id,
                SupportHandoff.status != "closed",
                SupportHandoff.deleted_at.is_(None),
            )
        ).scalar_one()
    )


def create_handoff(
    db: Session,
    bus: EventBus,
    *,
    member_id: uuid.UUID,
    source: str,
    source_ref: str | None,
    category: str | None,
    content: str,
    image_keys: list[str],
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    max_open: int,
    timezone_name: str,
    segments,
) -> dict:
    body = content.strip()
    if not body:
        raise ApiError(422, "INVALID_CONTENT", "content 不能为空")

    # Per-member serialisation. The member row belongs to the IAM module and is
    # not part of this ticket, so we take a transaction-scoped advisory lock
    # keyed by member_id instead of SELECT ... FOR UPDATE on a foreign table.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"support:{member_id}"})

    if _open_count(db, member_id) >= max_open:
        raise ApiError(
            409,
            "TOO_MANY_OPEN_HANDOFFS",
            f"未关闭的请求最多 {max_open} 个",
            max_open=max_open,
        )

    handoff = SupportHandoff(
        member_id=member_id,
        source=source,
        source_ref=source_ref,
        category=category,
        content=body,
        image_keys=list(image_keys),
        status="queued",
        org_id=org_id,
        site_id=site_id,
        created_by=member_id,
    )
    db.add(handoff)
    db.flush()

    bus.publish(
        "support.handoff_created",
        {
            "handoff_id": str(handoff.id),
            "member_id": str(member_id),
            "source": source,
            "category": category,
        },
    )

    in_work_hours = is_work_time(segments, timezone_name)
    return _serialize_handoff(handoff, in_work_hours=in_work_hours)


def list_handoffs(db: Session, member_id: uuid.UUID, status: str | None, timezone_name: str, segments) -> dict:
    if status is not None and status not in STATUSES:
        raise ApiError(422, "INVALID_STATUS", "未知状态枚举")
    statement = select(SupportHandoff).where(
        SupportHandoff.member_id == member_id,
        SupportHandoff.deleted_at.is_(None),
    )
    if status:
        statement = statement.where(SupportHandoff.status == status)
    statement = statement.order_by(SupportHandoff.created_at.desc())
    rows = db.execute(statement).scalars()
    in_work_hours = is_work_time(segments, timezone_name)
    return {"items": [_serialize_handoff(row, in_work_hours=in_work_hours) for row in rows]}


def resolve_own_handoff(db: Session, member_id: uuid.UUID, handoff_id: str | uuid.UUID) -> SupportHandoff:
    """Ownership check used as a FastAPI dependency, before any body validation.

    A malformed id returns the same 404 as a foreign id: the API must not let a
    caller distinguish "exists but not yours" from "not a valid id".
    """

    try:
        parsed = handoff_id if isinstance(handoff_id, uuid.UUID) else uuid.UUID(str(handoff_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ApiError(404, "HANDOFF_NOT_FOUND", "请求不存在") from exc
    handoff = db.execute(
        select(SupportHandoff).where(
            SupportHandoff.id == parsed,
            SupportHandoff.member_id == member_id,
            SupportHandoff.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if handoff is None:
        # 404 rather than 403: do not reveal that somebody else's request exists.
        raise ApiError(404, "HANDOFF_NOT_FOUND", "请求不存在")
    return handoff


def detail_for_handoff(db: Session, handoff: SupportHandoff, timezone_name: str, segments) -> dict:
    messages = db.execute(
        select(SupportHandoffMessage)
        .where(
            SupportHandoffMessage.handoff_id == handoff.id,
            SupportHandoffMessage.deleted_at.is_(None),
        )
        .order_by(SupportHandoffMessage.created_at.asc())
    ).scalars()
    payload = _serialize_handoff(handoff, in_work_hours=is_work_time(segments, timezone_name))
    payload["messages"] = [_serialize_message(message) for message in messages]
    return payload


def append_to_handoff(db: Session, handoff: SupportHandoff, member_id: uuid.UUID, content: str) -> dict:
    if handoff.status == "closed":
        raise ApiError(409, "HANDOFF_CLOSED", "请求已关闭，不能继续追加消息")
    body = content.strip()
    if not body:
        raise ApiError(422, "INVALID_CONTENT", "content 不能为空")

    message = SupportHandoffMessage(
        handoff_id=handoff.id,
        sender_type="member",
        content=body,
        org_id=handoff.org_id,
        site_id=handoff.site_id,
        created_by=member_id,
    )
    db.add(message)
    if handoff.status == "replied":
        handoff.status = "in_progress"
    db.flush()
    return _serialize_message(message)


def add_staff_reply(
    db: Session,
    bus: EventBus,
    *,
    handoff_id: uuid.UUID,
    staff_id: uuid.UUID,
    content: str,
    staff_display_name: str | None = None,
) -> dict:
    """Called by the workbench; member-facing API never invokes it directly."""

    body = content.strip()
    if not body:
        raise ApiError(422, "INVALID_CONTENT", "content 不能为空")
    if len(body) > 500:
        raise ApiError(422, "INVALID_CONTENT", "content 不能超过 500 字")

    handoff = db.execute(
        select(SupportHandoff).where(SupportHandoff.id == handoff_id).with_for_update()
    ).scalar_one_or_none()
    if handoff is None:
        raise ApiError(404, "HANDOFF_NOT_FOUND", "请求不存在")
    if handoff.status == "closed":
        raise ApiError(409, "HANDOFF_CLOSED", "请求已关闭，不能再回复")

    sanitized, hits = scrub_contacts(body)
    if hits:
        db.add(
            AlertLog(
                event_type="support_contact_scrubbed",
                entity_type="support_handoff",
                entity_id=handoff.id,
                detail={"hit_types": hits},
            )
        )

    now = _now()
    display_name, _ = scrub_contacts(staff_display_name or DEFAULT_STAFF_NAME)
    message = SupportHandoffMessage(
        handoff_id=handoff.id,
        sender_type="staff",
        content=sanitized,
        sender_display_name=display_name[:64],
        org_id=handoff.org_id,
        site_id=handoff.site_id,
        created_by=staff_id,
    )
    db.add(message)
    if handoff.first_reply_at is None:
        handoff.first_reply_at = now
    handoff.status = "replied"
    handoff.assigned_to = handoff.assigned_to or staff_id
    db.flush()

    bus.publish(
        "support.replied",
        {
            "handoff_id": str(handoff.id),
            "member_id": str(handoff.member_id),
            "staff_id": str(staff_id),
        },
    )
    return _serialize_message(message)


def close_handoff(db: Session, handoff_id: uuid.UUID) -> None:
    handoff = db.execute(
        select(SupportHandoff).where(SupportHandoff.id == handoff_id).with_for_update()
    ).scalar_one_or_none()
    if handoff is None:
        raise ApiError(404, "HANDOFF_NOT_FOUND", "请求不存在")
    handoff.status = "closed"
    handoff.closed_at = _now()
    db.flush()
