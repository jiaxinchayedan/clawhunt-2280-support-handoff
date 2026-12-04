"""Runtime configuration from environment variables only."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    support_work_hours: str
    timezone: str
    org_id: str
    site_id: str
    max_open_handoffs: int


def load_settings() -> Settings:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL is required")
    return Settings(
        database_url=database_url,
        support_work_hours=os.getenv("SUPPORT_WORK_HOURS", "Mon-Fri 09:00-18:00"),
        timezone=os.getenv("SUPPORT_TIMEZONE", "Asia/Shanghai"),
        org_id=os.getenv("DEFAULT_ORG_ID", "00000000-0000-0000-0000-000000000001"),
        site_id=os.getenv("DEFAULT_SITE_ID", "00000000-0000-0000-0000-000000000002"),
        max_open_handoffs=int(os.getenv("SUPPORT_MAX_OPEN_HANDOFFS", "3")),
    )
