"""Deterministic gates. Pure: no I/O beyond the arguments."""

from __future__ import annotations

import re

from teardown_kit.contracts import Claim


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def ungrounded(claims: list[Claim], texts: dict[str, str]) -> list[Claim]:
    """Claims whose verbatim quote is missing from their source text (fabricated or mis-sourced)."""
    return [
        c for c in claims if _norm(c.quote) not in _norm(texts.get(c.source_file, ""))
    ]
