"""Request models for the support hand-off API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HandoffCreate(BaseModel):
    source: Literal["faq", "butler", "manual"]
    source_ref: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=64)
    content: str = Field(min_length=1, max_length=500)
    image_keys: list[str] = Field(default_factory=list, max_length=3)


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=500)
