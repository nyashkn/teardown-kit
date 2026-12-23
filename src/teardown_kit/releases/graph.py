"""From the two judges' answers to one label per bullet, one feature and move per bullet, and one state per feature."""

from __future__ import annotations

import gzip
import json
from collections import defaultdict
from datetime import date, timedelta

from teardown_kit.releases.data import (
    ALPHA,
    AREAS,
    HALF_LIFE,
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
    """Every bullet with its settled labels, its main `feature` (None for routine lines) and `move`, and `also`: the
    (feature, move) pairs of the other features it names."""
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
        x["also"] = []
        if x["type"] == "routine":
            if i in p.also:
                raise ReleasesError(
                    f"also.tsv: {i} is a routine line, it names no feature"
                )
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
        for other, move in p.also.get(i, []):
            if other != feature:  # a feature counts once per line
                x["also"].append(
                    (other, "improved" if move == "added" and other in seen else move)
                )
                seen.add(other)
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
    if (
        first >= start
    ):  # a recent first line that announces nothing new is upkeep of something older than the log
        return "new" if changes[0][1] == "added" else "maintaining"
    lately = sum(d >= start for d, _ in changes)
    if not lately:
        # measured on the log's own clock (lines written since), so a vendor who writes rarely is not read as quitting
        share = len(changes) / sum(d >= first for d in everything)
        silent = sum(d > last for d in everything)
        return "dormant" if (1 - share) ** silent < ALPHA else "occasional"
    share_now = lately / sum(d >= start for d in everything)
    share_before = (len(changes) - lately) / sum(first <= d < start for d in everything)
    return "investing" if lately >= 4 and share_now > share_before else "maintaining"


def decayed(dates: list[str], at: date) -> float:
    """Changes up to `at`, each worth half as much for every HALF_LIFE days of age."""
    ages = (at - date.fromisoformat(d) for d in dates)
    return sum(2 ** (-a.days / HALF_LIFE) for a in ages if a.days >= 0)


def month_ends(first: str, last: str) -> list[date]:
    """The last day of every month from `first` to `last`, the final one cut at `last`."""
    out, d, end = [], date.fromisoformat(first).replace(day=1), date.fromisoformat(last)
    while d <= end:
        d = (d + timedelta(days=32)).replace(day=1)
        out.append(min(d - timedelta(days=1), end))
    return out


def measures(
    dates: list[str], everything: list[str], months: list[date], start: str
) -> dict:
    """How hard a feature is being worked, and how fast that is fading. `trend` compares its share of recent-weighted
    changes now with its share of all changes since it first appeared (above 1 is heating up); not given while new."""
    end = months[-1]
    now = decayed(dates, end)
    share_life = len(dates) / sum(d >= dates[0] for d in everything)
    return {
        "intensity": round(now, 1),
        "trend": None
        if dates[0] >= start
        else round(now / decayed(everything, end) / share_life, 1),
        "silent": (end - date.fromisoformat(dates[-1])).days,
        "curve": [round(decayed(dates, m), 2) for m in months],
    }


def graph(p: Product) -> dict:
    """Bullets, the features that have changes (with their state), the links between them, and the features with none."""
    bs = labelled(p)
    start = since(p.bullets[-1]["date"])
    # one mention per (line, feature it names): a line naming two features is work on both
    mentions = [
        (x, f, m)
        for x in bs
        for f, m in [(x["feature"], x["move"]), *x["also"]]
        if m != "routine"
    ]
    everything = [x["date"] for x, _, _ in mentions]
    months = month_ends(p.bullets[0]["date"], p.bullets[-1]["date"])
    feats, empty = [], []
    for f in p.features:
        mine = [(x, m) for x, key, m in mentions if key == f["key"]]
        if not mine:
            empty.append(f["key"])
            continue
        dates = [x["date"] for x, _ in mine]
        feats.append(
            f
            | measures(dates, everything, months, start)
            | {
                "state": state_of([(x["date"], m) for x, m in mine], everything, start),
                "first": dates[0],
                "last": dates[-1],
                "ids": [x["id"] for x, _ in mine],
                "moves": [m for _, m in mine],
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
