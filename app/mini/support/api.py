"""Member-facing support hand-off endpoints (4 routes)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.orm import Session

from app.config import load_settings
from app.db import get_db
from app.errors import ApiError
from app.mini.support import service
from app.mini.support.schemas import HandoffCreate, MessageCreate
from app.models import SupportHandoff

router = APIRouter(prefix="/api/mini/support", tags=["mini-support"])
settings = load_settings()


def _member_id(x_member_id: str | None = Header(default=None, alias="X-Member-Id")) -> uuid.UUID:
    if not x_member_id:
        raise ApiError(401, "MEMBER_REQUIRED", "需要登录会员身份")
    try:
        return uuid.UUID(x_member_id)
    except ValueError as exc:
        raise ApiError(401, "INVALID_MEMBER_ID", "X-Member-Id 不是合法 UUID") from exc


def _context(request: Request):
    return request.app.state.work_segments, request.app.state.settings.timezone


def own_handoff(
    handoff_id: str,
    db: Session = Depends(get_db),
    member_id: uuid.UUID = Depends(_member_id),
) -> SupportHandoff:
    """Resolve ownership before body validation, so foreign ids always return 404."""

    return service.resolve_own_handoff(db, member_id, handoff_id)


@router.post("/handoffs", status_code=status.HTTP_201_CREATED)
def create_handoff(
    payload: HandoffCreate,
    request: Request,
    db: Session = Depends(get_db),
    member_id: uuid.UUID = Depends(_member_id),
) -> dict:
    segments, tz_name = _context(request)
    return service.create_handoff(
        db,
        request.app.state.event_bus,
        member_id=member_id,
        source=payload.source,
        source_ref=payload.source_ref,
        category=payload.category,
        content=payload.content,
        image_keys=payload.image_keys,
        org_id=uuid.UUID(settings.org_id),
        site_id=uuid.UUID(settings.site_id),
        max_open=settings.max_open_handoffs,
        timezone_name=tz_name,
        segments=segments,
    )


@router.get("/handoffs")
def list_handoffs(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    member_id: uuid.UUID = Depends(_member_id),
) -> dict:
    segments, tz_name = _context(request)
    return service.list_handoffs(db, member_id, status_filter, tz_name, segments)


@router.get("/handoffs/{handoff_id}")
def get_handoff(
    request: Request,
    handoff: SupportHandoff = Depends(own_handoff),
    db: Session = Depends(get_db),
) -> dict:
    segments, tz_name = _context(request)
    return service.detail_for_handoff(db, handoff, tz_name, segments)


def own_open_handoff(handoff: SupportHandoff = Depends(own_handoff)) -> SupportHandoff:
    if handoff.status == "closed":
        raise ApiError(409, "HANDOFF_CLOSED", "请求已关闭，不能继续追加消息")
    return handoff


@router.post("/handoffs/{handoff_id}/messages", status_code=status.HTTP_201_CREATED)
def append_message(
    payload: MessageCreate,
    handoff: SupportHandoff = Depends(own_open_handoff),
    db: Session = Depends(get_db),
    member_id: uuid.UUID = Depends(_member_id),
) -> dict:
    return service.append_to_handoff(db, handoff, member_id, payload.content)
