"""Outbound event bus.

The workbench consumes support.handoff_created / support.replied. Until the real
message bus is wired, an in-process recorder keeps the contract and lets tests
assert exactly what would be published; README documents the replacement point.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from app import clock


@dataclass(frozen=True)
class Event:
    name: str
    payload: dict
    emitted_at: datetime


class EventBus(Protocol):
    def publish(self, name: str, payload: dict) -> None: ...


@dataclass
class InProcessEventBus:
    events: list[Event] = field(default_factory=list)

    def publish(self, name: str, payload: dict) -> None:
        self.events.append(Event(name=name, payload=payload, emitted_at=clock.now_utc()))

    def of_type(self, name: str) -> list[Event]:
        return [event for event in self.events if event.name == name]
