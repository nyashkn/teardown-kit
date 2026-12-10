"""Check a flow brief against the evidence: claim ids exist, screens exist and belong to the flow, third-party material
sits only under its own heading, the front-matter counts match the body, the sections are there.

SchoolAI's checker, generalised: the flow files come from `teardown-kit flows`; a frame's `origin` and a claim's origin
decide the third-party set, so the rule survives a subject with no third-party class (nothing is third-party then).
"""

from __future__ import annotations

import re
from pathlib import Path

HEAD = "## Third-party live-UI evidence"
SECTIONS = (
    "## TL;DR",
    "## The journey, step by step",
    "## UX design choices worth copying or avoiding",
    "## Cross-flow handoffs",
    "## Not visible",
)
CLAIM = r"\[c:([\w-]+)\]"
SCREEN = r"corpus/screens/[\w-]+\.(?:jpg|png|webp|jpeg|gif)"


def check(
    text: str,
    *,
    claim_ids: set[str],
    flow: dict,
    frames: dict | None = None,
    root: Path | str = ".",
    sections: tuple[str, ...] = SECTIONS,
    min_screens: int = 10,
    third_party_claims: set[str] | None = None,
    third_party_frames: set[str] | None = None,
) -> list[str]:
    """Every problem, or [] when the brief agrees with the evidence."""
    root = Path(root)
    src = frames or flow
    fr = src.get("frames") or flow.get("frames") or []
    vid_claims = (
        src.get("video_claims")
        or flow.get("video_claims")
        or src.get("claims")
        or flow.get("claims")
        or []
    )
    web_ok = {s["file"] for s in flow.get("screens") or []}
    frame_ok = {f["file"] for f in fr}
    third_c = set(third_party_claims or set()) | {
        c["id"] for c in vid_claims if c.get("origin") == "third_party"
    }
    third_f = set(third_party_frames or set()) | {
        f["file"] for f in fr if f.get("origin") == "third_party"
    }
    head, _, tail = text.partition(HEAD)
    problems: list[str] = []
    cited = set(re.findall(CLAIM, text))
    shots = set(re.findall(SCREEN, text))
    problems += [f"unknown claim id {c}" for c in sorted(cited - claim_ids)]
    problems += [
        f"screen not on disk: {s}" for s in sorted(shots) if not (root / s).is_file()
    ]
    problems += [
        f"screen not a candidate of this flow: {s}"
        for s in sorted(shots - web_ok - frame_ok)
        if (root / s).is_file()
    ]
    problems += [
        f"third-party claim outside the third-party section: {c}"
        for c in sorted(set(re.findall(CLAIM, head)) & third_c)
    ]
    problems += [
        f"third-party frame outside the third-party section: {s}"
        for s in sorted(set(re.findall(SCREEN, head)) & third_f)
    ]
    if tail:
        problems += [
            f"vendor item inside the third-party section: {c}"
            for c in sorted(set(re.findall(CLAIM, tail)) - third_c)
        ]
        problems += [
            f"vendor frame inside the third-party section: {s}"
            for s in sorted(set(re.findall(SCREEN, tail)) - third_f)
        ]
    else:
        problems.append(f"missing section {HEAD}")
    for key, n in (("evidence_claims", len(cited)), ("evidence_screens", len(shots))):
        m = re.search(rf"^{key}:\s*(\d+)", text, re.MULTILINE)
        if not m:
            problems.append(f"front matter lacks {key}")
        elif int(m.group(1)) != n:
            problems.append(f"{key} says {m.group(1)}, body cites {n}")
    for h in sections:
        if h not in text:
            problems.append(f"missing section {h}")
    need = min(min_screens, len(web_ok))
    if len(shots & web_ok) < need:
        problems.append(
            f"only {len(shots & web_ok)} web screens cited; need at least {need}"
        )
    return problems
