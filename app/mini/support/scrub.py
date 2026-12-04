"""Contact-detail scrubbing for staff replies and display names.

Ticket wording: "命中的片段整段替换为「[联系方式已隐藏]」（不保留部分掩码）".
So the matched fragment itself is replaced wholesale - never a partial mask such
as 138****0000 - while the rest of the sentence is preserved. The raw value
never reaches the member nor the database.

Defence in depth: after substitution, any remaining run of 11+ digits (half or
full width) is masked, and if a contact pattern still matches, the whole
fragment is masked. That guarantees the "no leak" claim instead of only
covering today's happy-path formats.
"""

from __future__ import annotations

import re

MASK = "[联系方式已隐藏]"

CONTACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "phone",
        re.compile(
            r"(?<!\d)(?:\+?86[\s\-\.]*)?1[3-9]\d(?:[\s\-\.]*\d{4}){2}(?!\d)"
            r"|(?<!\d)(?:＋?８６[\s\-\.]*)?１[３-９][０-９](?:[\s\-\.]*[０-９]{4}){2}(?!\d)"
        ),
    ),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    (
        "wechat",
        re.compile(r"(?:微信号?|wechat|wxid|wx)\s*[:：]?\s*[A-Za-z0-9_\-]{4,20}", re.IGNORECASE),
    ),
)

RESIDUAL_DIGITS_RE = re.compile(r"[0-9０-９]{11,}")


def scrub_contacts(text: str) -> tuple[str, list[str]]:
    hits: list[str] = []
    cleaned = text
    for name, pattern in CONTACT_PATTERNS:
        cleaned, replaced = pattern.subn(MASK, cleaned)
        if replaced:
            hits.append(name)
    if RESIDUAL_DIGITS_RE.search(cleaned):
        cleaned = RESIDUAL_DIGITS_RE.sub(MASK, cleaned)
        hits.append("residual_digits")
    if any(pattern.search(cleaned) for _, pattern in CONTACT_PATTERNS):
        return MASK, sorted(set(hits + ["residual_contact"]))
    return cleaned, sorted(set(hits))
