"""Test harness: real PostgreSQL + real Alembic migration, frozen clock."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import pytest

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/clawhunt_2280_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("SUPPORT_WORK_HOURS", "Mon-Fri 09:00-18:00")

ROOT = Path(__file__).resolve().parents[1]


def _ensure_database() -> None:
    import psycopg

    parts = urlsplit(TEST_DATABASE_URL.replace("postgresql+psycopg://", "postgresql://"))
    database = parts.path.lstrip("/")
    admin_dsn = f"postgresql://{parts.username}:{parts.password}@{parts.hostname}:{parts.port or 5432}/postgres"
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (database,)).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{database}"')


@pytest.fixture(scope="session")
def database() -> None:
    _ensure_database()
    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_db(database):
    from sqlalchemy import text

    from app.db import engine

    with engine.begin() as conn:
        conn.execute(
            text("TRUNCATE alert_logs, support_handoff_messages, support_handoffs CASCADE")
        )
    yield


@pytest.fixture
def client(clean_db):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.mini.support.events import InProcessEventBus

    app.state.event_bus = InProcessEventBus()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def freeze(monkeypatch):
    from app import clock

    state = {"now": datetime(2026, 12, 2, 2, 0, tzinfo=timezone.utc)}  # Wed 10:00 +08
    monkeypatch.setattr(clock, "now_utc", lambda: state["now"])

    def set_utc(value: datetime) -> datetime:
        state["now"] = value
        return value

    def advance(seconds: int) -> datetime:
        state["now"] = state["now"] + timedelta(seconds=seconds)
        return state["now"]

    set_utc.advance = advance  # type: ignore[attr-defined]
    return set_utc
