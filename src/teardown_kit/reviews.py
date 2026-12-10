"""Public app-store reviews: theme tagging by keyword rules, and small helpers shared by the store providers.

Themes are OUR READ: a subject's `reviews.yml` names each theme and its regex; a review carries every theme whose
rule hits its text. Counts are of reviews that carry a theme, so one review can count under several. `script_of`
classifies the writing system, which is how a sweep finds the reviews a single-language pull would miss.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from teardown_kit.contracts import Review

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
LATIN = re.compile(r"[A-Za-z]")
OTHER = re.compile(
    r"[\u0A80-\u0AFF\u0B80-\u0BFF\u0C00-\u0C7F\u0980-\u09FF\u0A00-\u0A7F\u0600-\u06FF]"
)


def script_of(text: str) -> str:
    dev, lat, other = (
        len(DEVANAGARI.findall(text)),
        len(LATIN.findall(text)),
        len(OTHER.findall(text)),
    )
    if dev and lat:
        return "mixed"
    return "devanagari" if dev else "other" if other else "latin" if lat else "none"


def load(path: Path | str) -> list[Review]:
    p = Path(path)
    files = sorted(p.rglob("*.jsonl")) if p.is_dir() else [p]
    return [
        Review.model_validate_json(ln)
        for f in files
        for ln in f.read_text().splitlines()
        if ln.strip()
    ]


def rules(path: Path | str) -> dict[str, re.Pattern]:
    """{theme: compiled rule} from a YAML mapping `rules: {theme: regex}`."""
    import yaml

    d = yaml.safe_load(Path(path).read_text()) or {}
    out = d.get("rules") if isinstance(d.get("rules"), dict) else d
    if not isinstance(out, dict) or not out:
        raise ValueError(f"{path}: need a mapping of theme to regex")
    return {k: re.compile(v, re.IGNORECASE) for k, v in out.items()}


def tag(recs: list[Review], rules_: dict[str, re.Pattern]) -> list[Review]:
    """Every review gets all themes whose rule hits its title or text; a gap record passes through untouched."""
    return [
        r
        if r.gap
        else r.model_copy(
            update={
                "themes": sorted(
                    k
                    for k, rx in rules_.items()
                    if rx.search(f"{r.title or ''}\n{r.text}")
                )
            }
        )
        for r in recs
    ]


def counts(recs: list[Review]) -> dict:
    """Reviews read, reviews with text, themes by count, ratings, scripts and gap records: what a reviews page cites."""
    live = [r for r in recs if not r.gap]
    return {
        "read": len(recs),
        "gap_records": len(recs) - len(live),
        "with_text": sum(1 for r in live if r.text.strip()),
        "themes": dict(Counter(t for r in live for t in r.themes).most_common()),
        "ratings": dict(sorted(Counter(r.rating for r in live if r.rating).items())),
        "scripts": dict(Counter(r.script for r in live if r.script).most_common()),
        "apps": dict(Counter(r.app for r in live).most_common()),
    }
