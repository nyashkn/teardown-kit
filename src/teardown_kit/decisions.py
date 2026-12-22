"""The Decision catalogue: one normalised contract over the layouts the four subject runs wrote, plus a validator.

`normalise` accepts each subject's shape: `region` or `box`; `screen` as the image path (with graide's `pic`) or the
screen class; `seen` screen | string | strings | ui-string; `why_by` read | stated or `why_basis` OUR READ | STATED;
lens tags as `{lens, id}`, `{lens, new: {key, name, definition}}`, `{lens, term, name, definition, new: bool}` or a
bare lens string with `term` / `term_new`. A row with no title (smart-paper) takes its first words of `what`.

`validate` is the gate: a screen that is not on disk, a claim or lens id that does not exist, a box outside the
image, a stated reason with no claim, a new term without a definition, a repeated or out-of-order id, a stage off the
axis, or a catalogue with no result/feedback screens fails. Limits are parameters, not laws (ADR 0006).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from teardown_kit.contracts import Decision, LensTag, NewTerm

SEEN = {
    "screen": "screen",
    "string": "string",
    "strings": "string",
    "ui-string": "string",
}
WHY = {"OUR READ": "read", "STATED": "stated", "THIRD-PARTY": "read"}
RESULT_KINDS = {
    "result",
    "feedback",
    "analytics",
    "review",
    "alert",
    "next-steps",
    "report-card",
}
STAGES_OK = {"none", "offaxis"}
REQUIRED = ("title", "element", "what", "why")


def _title(r: dict) -> str:
    if r.get("title"):
        return r["title"].strip()
    words = (r.get("what") or "").strip()
    return words if len(words) <= 80 else words[:80].rsplit(" ", 1)[0] + "…"


def _lens(item, lens: str | None = None) -> LensTag:
    """One tag in any of the four shapes, or the bare-string form (graide: `lens` string + `term` / `term_new`)."""
    if isinstance(item, str):
        return LensTag(lens=item)
    lens = str(item.get("lens") or lens or "")
    new = item.get("new")
    if isinstance(new, dict) and new:  # schoolai / examai
        return LensTag(lens=lens, new=NewTerm(**new))
    if isinstance(new, bool):  # smart-paper: the term fields above carry a new term
        if new:
            return LensTag(
                lens=lens,
                new=NewTerm(
                    key=item.get("term") or _slug(item.get("name") or ""),
                    name=item.get("name") or item["term"],
                    definition=item.get("definition") or "",
                ),
            )
        return LensTag(lens=lens, term=item.get("term"))
    if item.get("id"):  # schoolai / examai existing term
        return LensTag(lens=lens, term=item["id"])
    return LensTag(lens=lens, term=item.get("term"))


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "term"


def normalise(r: dict) -> Decision:
    """One legacy row -> the contract. Pure; no file checks (that is `validate`)."""
    seen = SEEN.get(str(r.get("seen", "screen")), "screen")
    tags: list[LensTag] = []
    if isinstance(r.get("lens"), str):  # graide
        tags.append(_lens(r["lens"]))
        term, new = r.get("term"), r.get("term_new")
        if isinstance(term, dict) and term.get("id"):
            tags = [LensTag(lens=str(term.get("lens") or r["lens"]), term=term["id"])]
        if isinstance(new, dict) and new:
            tags = [
                LensTag(
                    lens=str((term or {}).get("lens") or r["lens"]),
                    new=NewTerm(
                        key=_slug(new.get("name") or ""),
                        name=new.get("name") or "",
                        definition=new.get("definition") or "",
                    ),
                )
            ]
    else:
        tags = [_lens(x) for x in r.get("lens") or []]
    screen = r.get("pic") or r.get("screen")
    return Decision(
        id=r["id"],
        title=_title(r),
        screen=screen,
        also=list(r.get("also") or []),
        box=r.get("box") or r.get("region"),
        seen=seen,
        element=r.get("element") or "",
        kind=r.get("kind") or r.get("cls"),
        what=r.get("what") or "",
        communicates=r.get("communicates"),
        why=r.get("why") or "",
        why_by=WHY.get(
            str(r.get("why_basis") or "").upper(), r.get("why_by") or "read"
        ),
        claims=list(r.get("claims") or []),
        why_claims=list(r.get("why_claims") or []),
        lens=tags,
        actor=r.get("actor"),
        stage=r.get("stage"),
        patterns=[str(p) for p in r.get("patterns") or []],
        handoffs=[int(h) for h in r.get("handoffs") or [] if str(h).isdigit()],
        kuze=r.get("kuze"),
        caveat=r.get("caveat") or r.get("note"),
        stamp=r.get("stamp"),
        source=r.get("source"),
    )


def load(path: Path | str) -> list[Decision]:
    """A JSONL file, or every *.jsonl under a directory, as Decisions (legacy rows are normalised)."""
    p = Path(path)
    files = sorted(p.glob("*.jsonl")) if p.is_dir() else [p]
    files = [f for f in files if f.name != "patterns.jsonl"]  # shares out/replicate
    return [
        normalise(json.loads(ln))
        for f in files
        for ln in f.read_text().splitlines()
        if ln.strip()
    ]


def lens_ids(lenses: Path | str) -> dict[str, dict[str, dict]]:
    """{lens: {term id: term}} from lenses/*.yml, the vocabulary the ids must live in."""
    import yaml

    out: dict[str, dict[str, dict]] = {}
    for f in sorted(Path(lenses).glob("*.yml")):
        d = yaml.safe_load(f.read_text()) or {}
        out[d.get("lens") or f.stem] = {t["id"]: t for t in d.get("terms") or []}
    return out


def _lens_key(lens: str, terms: dict[str, dict[str, dict]]) -> str:
    """A legacy short lens name resolves when it prefixes exactly one known file (`product-design` -> `product-design-edtech`)."""
    if lens in terms:
        return lens
    matches = [k for k in terms if k.startswith(lens)]
    return matches[0] if len(matches) == 1 else lens


def validate(
    rows: list[Decision],
    *,
    claim_ids: set[str] | None = None,
    terms: dict[str, dict[str, dict]] | None = None,
    root: Path | str = ".",
    stages: set[str] | None = None,
    rows_range: tuple[int, int] | None = None,
    result_share: float | None = 0.60,
    result_kinds: set[str] = RESULT_KINDS,
) -> list[str]:
    """Every problem, or [] when the catalogue is sound. `root` resolves relative screen paths."""
    bad: list[str] = []
    seen_ids: set[str] = set()
    for n, r in enumerate(rows, 1):
        i = r.id or f"row {n}"

        def no(msg, i=i):
            bad.append(f"{i}: {msg}")

        if r.id != f"D{n:02d}" or r.id in seen_ids:
            no(f"id is not D{n:02d} or is repeated")
        seen_ids.add(r.id)
        for k in REQUIRED:
            if not getattr(r, k).strip():
                no(f"empty {k}")
        if r.why_by not in ("read", "stated"):
            no("why_by is neither read nor stated")
        if r.why_by == "stated" and not (r.claims or r.why_claims):
            no("a stated reason cites no claim")
        if claim_ids is not None:
            for c in [*r.claims, *r.why_claims]:
                if c not in claim_ids:
                    no(f"claim {c} is not in the evidence")
        if r.seen == "screen":
            if not r.screen:
                no("a screen row cites no screen")
            elif not (Path(root) / r.screen).is_file():
                no(f"screen {r.screen} is not on disk")
            for p in r.also:
                if not (Path(root) / p).is_file():
                    no(f"also screen {p} is not on disk")
            if not r.box:
                no("a screen row marks no box")
        else:
            if r.box:
                no("a string-only row carries a box")
            if not (r.claims or r.why_claims or r.source):
                no(
                    "a string-only row cites the claim (or the file) that carries the string"
                )
        if r.box:
            if len(r.box) != 4:
                no("box must be [x, y, width, height]")
            else:
                x, y, w, h = r.box
                if not (0 <= x and 0 <= y and w > 0 and h > 0):
                    no(f"box {r.box} has no positive area at a non-negative origin")
                elif x + w > 100.1 or y + h > 100.1:
                    no(f"box {r.box} is outside the image")
        if stages is not None and r.stage not in stages | STAGES_OK:
            no(f"stage {r.stage} is not a block of the axis")
        if not r.lens:
            no("no lens")
        for t in r.lens:
            tag_lens = _lens_key(t.lens, terms) if terms is not None else t.lens
            if terms is not None and tag_lens not in terms:
                no(f"lens {t.lens} is not a lens file")
            if t.term and t.new:
                no("a tag has both an existing term and a new one")
            elif t.term:
                if terms is not None and t.term not in terms.get(tag_lens, {}):
                    no(f"lens term {t.lens}/{t.term} is not in the lens yml")
            elif t.new:
                if not (t.new.key and t.new.name and t.new.definition.strip()):
                    no("a new term needs a key, a name and a definition")
                elif terms is not None and t.new.key in terms.get(tag_lens, {}):
                    no(f"new term {t.new.key} is already a term of {t.lens}")
            else:
                no("a tag names neither a term nor a new term")
    if rows_range and not rows_range[0] <= len(rows) <= rows_range[1]:
        bad.append(f"{len(rows)} rows, outside {rows_range[0]} to {rows_range[1]}")
    kinds = Counter(r.kind for r in rows if r.kind)
    if rows and result_share and kinds:
        res = sum(n for k, n in kinds.items() if k in result_kinds)
        if res < result_share * len(rows):
            bad.append(
                f"only {res} of {len(rows)} rows are on result, feedback or review screens "
                f"({result_share:.0%} needed)"
            )
    return bad
