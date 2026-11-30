"""Collapse claims that quote the same text (ADR 0005: dedupe before derivation). Pure, no I/O.

llms-full.txt repeats site pages and a site banner repeats on every page, so one quote arrives under several
source files. Keep one claim per normalised quote (the first, preferring one not from llms-full) and return a
record of what was folded in: nothing is silently lost.
"""

from __future__ import annotations

import re
from collections import defaultdict

from teardown_kit.contracts import Claim


def norm(quote: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", quote.lower()).strip()


def dedupe(
    claims: list[Claim], *, deprioritise: str = r"llms-?full"
) -> tuple[list[Claim], list[dict]]:
    """Return (kept, dups). dups has one record per group that lost members: kept_id, n, dropped_ids,
    dropped_open_codes, also_in (source_urls other than the kept claim's)."""
    low = re.compile(deprioritise, re.IGNORECASE)
    groups: dict[str, list[Claim]] = defaultdict(list)
    for c in claims:  # dicts keep first-seen order, so output order is stable
        groups[norm(c.quote)].append(c)
    kept: list[Claim] = []
    dups: list[dict] = []
    for g in groups.values():
        best = next(
            (c for c in g if not low.search(c.source_file + c.source_url)), g[0]
        )
        kept.append(best)
        if len(g) > 1:
            rest = [c for c in g if c is not best]
            dups.append(
                {
                    "kept_id": best.id,
                    "n": len(g),
                    "dropped_ids": [c.id for c in rest],
                    "dropped_open_codes": sorted({c.open_code for c in rest}),
                    "also_in": sorted({c.source_url for c in rest} - {best.source_url}),
                }
            )
    return kept, dups
