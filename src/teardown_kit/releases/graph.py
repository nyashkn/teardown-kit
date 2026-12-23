"""From the two judges' answers to one label per bullet, one feature and move per bullet, and one state per feature."""

from __future__ import annotations

import gzip
import json
from collections import defaultdict

from teardown_kit.releases.data import (
    AREAS,
    TYPES,
    Product,
    ReleasesError,
    area,
)

JUDGES = ("perplexity/pplx-decider-v1.2", "liquid/d1.3")
WIDE = 0.7  # both judges must be this sure that a change widens reach
FIELDS = {"c": "cap", "p": "persona", "t": "type"}


def cache_rows(p: Product) -> list[dict]:
    f = p.folder / "judgments.jsonl.gz"
    if not f.is_file():
        return []
    with gzip.open(f, "rt") as fh:
        return [json.loads(ln) for ln in fh if ln.strip()]


def answers(p: Product, qset: str) -> list[dict[str, dict]]:
    """Per judge: {bullet id: {question letter: answer}}. A later row (a re-ask) wins."""
    out: dict[str, dict] = {m: {} for m in JUDGES}
    for row in cache_rows(p):
        if row["qset"] != qset or row["model"] not in out:
            continue
        for k, a in row["answers"].items():
            out[row["model"]].setdefault(k[1:], {})[k[0]] = a.get(
                "choice", a.get("noul")
            )
    return [out[m] for m in JUDGES]


def settled(p: Product) -> tuple[list[dict], list[str]]:
    """(labelled bullets, ids still to be asked). Where the judges agree, their answer. Otherwise a named capability beats
    quality.* (the tree's rule: a quality only when no capability is named), a named user beats 'all', 'routine' beats
    'better', then the first judge; overrides.tsv has the last word. `split` names the fields the judges disagreed on."""
    a, b = answers(p, "log")
    valid = {
        "cap": set(AREAS),
        "persona": set(p.users) | {"all"},
        "type": set(TYPES),
    }
    out, missing = [], []
    for x in p.bullets:
        i = x["id"]
        u, v = a.get(i, {}), b.get(i, {})
        if any(
            u.get(f) not in valid[n] or v.get(f) not in valid[n]
            for f, n in FIELDS.items()
        ):
            missing.append(i)
            continue
        row = x | {"split": []}
        for f, n in FIELDS.items():
            pick = u[f]
            if pick != v[f]:
                row["split"].append(n)
                if (
                    (
                        n == "cap"
                        and pick.startswith("quality.")
                        and not v[f].startswith("quality.")
                    )
                    or (n == "persona" and pick == "all")
                    or (n == "type" and v[f] == "routine")
                ):
                    pick = v[f]
            row[n] = p.overrides.get((i, n), pick)
        if pinned := p.overrides.get((i, "feature")):
            row["cap"] = area(pinned)  # a feature named by hand carries its area
        out.append(row)
    return out, missing


def need_features(p: Product, rows: list[dict]) -> None:
    """Every tree area with a real change needs at least one row in features.tsv."""
    have = {area(f["key"]) for f in p.features}
    lack = defaultdict(list)
    for x in rows:
        if x["type"] != "routine" and x["cap"] not in have:
            lack[x["cap"]].append(x["id"])
    if lack:
        raise ReleasesError(
            "features.tsv has no feature for: "
            + "; ".join(f"{c} ({len(v)} bullets, e.g. {v[0]})" for c, v in lack.items())
        )


def labelled(p: Product) -> list[dict]:
    """Every bullet with its settled labels, `feature` (None for routine lines) and `move`."""
    rows, missing = settled(p)
    if missing:
        raise ReleasesError(
            f"{len(missing)} of {len(p.bullets)} bullets have no labels: run `teardown-kit releases label`"
        )
    need_features(p, rows)
    keys = {f["key"] for f in p.features}
    by_area = defaultdict(list)
    for f in p.features:
        by_area[area(f["key"])].append(f["key"])
    a, b = answers(p, "feat")
    seen: set[str] = set()
    unasked = []
    for x in rows:
        i = x["id"]
        if x["type"] == "routine":
            x["feature"], x["move"] = None, "routine"
            continue
        options = by_area[x["cap"]]
        chosen = a.get(i, {}).get("f")
        feature = p.overrides.get((i, "feature")) or (
            options[0] if len(options) == 1 else chosen if chosen in options else None
        )
        wa, wb = a.get(i, {}).get("w"), b.get(i, {}).get("w")
        if feature is None or feature not in keys or wa is None or wb is None:
            unasked.append(i)
            continue
        x["feature"], x["cap"] = feature, area(feature)
        x["move"] = p.overrides.get((i, "move")) or (
            "added"
            if feature not in seen and x["type"] == "new"
            else "fixed"
            if x["type"] == "fix"
            else "extended"
            if wa >= WIDE and wb >= WIDE
            else "improved"
        )
        seen.add(feature)
    if unasked:
        raise ReleasesError(
            f"{len(unasked)} bullets have no feature answer (e.g. {unasked[0]}): run `teardown-kit releases label`"
        )
    return rows


def since(last: str) -> str:
    """The first day of the month six months before the last log date: where "lately" starts."""
    y, m = int(last[:4]), int(last[5:7]) - 6
    if m < 1:
        y, m = y - 1, m + 12
    return f"{y}-{m:02d}-01"


def state_of(changes: list[tuple[str, str]], everything: list[str], start: str) -> str:
    """One state from a feature's non-routine changes, as (date, move) in date order, decided in the order of STATES.
    `everything` is the dates of all non-routine changes: the pace of the whole log moves, so "investing" compares the
    feature's share of changes in the last six months with its share before."""
    first, last = changes[0][0], changes[-1][0]
    if all(move == "removed" for d, move in changes if d == last):
        return "retired"
    if first >= start:  # a recent first line that announces nothing new is upkeep of something older than the log
        return "new" if changes[0][1] == "added" else "maintaining"
    lately = sum(d >= start for d, _ in changes)
    if not lately:
        return "dormant"
    share_now = lately / sum(d >= start for d in everything)
    share_before = (len(changes) - lately) / sum(first <= d < start for d in everything)
    return "investing" if lately >= 4 and share_now > share_before else "maintaining"


def graph(p: Product) -> dict:
    """Bullets, the features that have changes (with their state), the links between them, and the features with none."""
    bs = labelled(p)
    start = since(p.bullets[-1]["date"])
    everything = [x["date"] for x in bs if x["move"] != "routine"]
    feats, empty = [], []
    for f in p.features:
        mine = [x for x in bs if x["feature"] == f["key"]]
        if not mine:
            empty.append(f["key"])
            continue
        feats.append(
            f
            | {
                "state": state_of(
                    [(x["date"], x["move"]) for x in mine], everything, start
                ),
                "first": mine[0]["date"],
                "last": mine[-1]["date"],
                "ids": [x["id"] for x in mine],
            }
        )
    keys = {f["key"] for f in feats}
    edges = [e for e in p.edges if e["from"] in keys and e["to"] in keys]
    return {
        "bullets": bs,
        "features": feats,
        "edges": edges,
        "empty": empty,
        "since": start,
    }
