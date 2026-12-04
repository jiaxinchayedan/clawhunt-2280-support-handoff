"""Contact-detail scrubbing for staff replies.

Rule from the ticket: a segment containing a phone / e-mail / WeChat id is
replaced as a whole with "[联系方式已隐藏]" - no partial masking, and the raw
value never reaches the member nor the database. A "segment" is a sentence
delimited by 。！？；or a newline; if the text has no delimiter the whole text
is replaced.
"""

from __future__ import annotations

import re

MASK = "[联系方式已隐藏]"

CONTACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("wechat", re.compile(r"(?:wxid|wechat|wx)\s*[:：]?\s*[A-Za-z0-9_\-]{4,20}", re.IGNORECASE)),
)

SENTENCE_RE = re.compile(r"([^。！？；\n]*[。！？；\n]?)")


def _hit_types(text: str) -> list[str]:
    return [name for name, pattern in CONTACT_PATTERNS if pattern.search(text)]


def scrub_contacts(text: str) -> tuple[str, list[str]]:
    hits = _hit_types(text)
    if not hits:
        return text, []

    pieces: list[str] = []
    for piece in SENTENCE_RE.findall(text):
        if not piece:
            continue
        if _hit_types(piece):
            pieces.append(MASK)
        else:
            pieces.append(piece)
    cleaned = "".join(pieces)

    # Defence in depth: if anything survived the segment pass, mask the whole text.
    if _hit_types(cleaned):
        cleaned = MASK
    return cleaned, sorted(set(hits))
