"""Typed-question helpers. A `noul` question answers P(one statement) — a probability, never a count.

"How many photos does the product show?" asked as `noul` returns how likely it is that the product shows photos, which
is not the count the brief wanted (friction logged by all four subjects). Ask a count as `count_bands` (a choice) and
ask a statement separately with `statement`.
"""

from __future__ import annotations

from teardown_kit.contracts import Question


def count_bands(
    qid: str, what: str, bands: list[str], *, state: dict[str, str] | None = None
) -> Question:
    """A count asked as ordered bands, e.g. `count_bands("photos", "photos shown", ["0", "1-2", "3-5", "6+"])`."""
    if len(bands) < 2 or len(set(bands)) != len(bands):
        raise ValueError("bands need at least two distinct options")
    return Question(
        id=qid,
        type="choice",
        instructions=f"How many {what}? Choose the band that holds the count, and never a wider one.",
        options=list(bands),
        state=state or {},
    )


def statement(qid: str, text: str, *, state: dict[str, str] | None = None) -> Question:
    """One positive statement as P(true); the false side covers absence, so it has no 'not applicable' escape."""
    return Question(id=qid, type="noul", instructions=text, state=state or {})
