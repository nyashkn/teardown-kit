"""A product's `releases/` folder: the change log (`log.jsonl`), the hand-written data files and the checks on them.

Nothing here imports the cross pages: `cross.shell` asks `graphs()` whether to show the Releases tab.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

TYPES = {
    "new": ["New", "Announces a capability, page or tool that did not exist before"],
    "better": [
        "Improved",
        "Makes something that already existed better or changes how it works",
    ],
    "fix": ["Fixed", "Repairs a bug or something broken"],
    "routine": [
        "Routine",
        "A generic line that names no specific change, such as 'general improvements'",
    ],
}
# Keep a Changelog words
MOVES = {
    "added": [
        "Added",
        "The first line about a feature, when it announces something new",
    ],
    "extended": [
        "Extended",
        "Both judges say it widens who or where can use something: a new user, device, language, format or market",
    ],
    "improved": [
        "Improved",
        "Makes something that exists better or changes how it works",
    ],
    "fixed": ["Fixed", "Repairs a bug"],
    "removed": ["Removed", "Takes a feature away (marked by hand)"],
    "routine": ["Routine", "A generic line that names no specific change"],
}
# in the order they are decided: the first that fits is the state
STATES = {
    "retired": ["Retired", "The latest change is a removal"],
    "new": ["New", "First shipped in the last six months"],
    "investing": [
        "Investing",
        "Older, 4 or more changes in the last six months and a bigger share of all changes than before",
    ],
    "maintaining": ["Maintaining", "Older, with a change in the last six months"],
    "dormant": [
        "Dormant",
        "No change in the last six months, a silence too long for its usual rhythm to be chance",
    ],
    "occasional": [
        "Occasional",
        "No change in the last six months, but it gets so few lines that this is normal",
    ],
}
# intensity: a change counts 1 on its day and half as much every HALF_LIFE days after
HALF_LIFE = 90
# dormant: the chance that the feature's usual share of lines would leave this silence is below ALPHA
ALPHA = 0.05
KEY = re.compile(r"[a-z0-9_-]+(\.[a-z0-9_-]+){1,2}")


def _tree() -> dict[str, dict]:
    return tomllib.loads((Path(__file__).parent / "tree.toml").read_text())


TREE = _tree()  # branch -> {"name", area -> [label, definition]}
# "branch.area" -> [branch name, area label, definition], in tree order: the capabilities of every product
AREAS = {
    f"{b}.{a}": [node["name"], *v]
    for b, node in TREE.items()
    for a, v in node.items()
    if a != "name"
}


def area(key: str) -> str:
    return ".".join(key.split(".")[:2])


ALL = ["Everyone or not said", "All users, or the bullet does not say who"]


class ReleasesError(Exception):
    """A releases input is missing or inconsistent; the message names what to do."""


def norm(s: str) -> str:
    """Whitespace collapsed and markdown bold dropped: how a log line and its raw page are compared."""
    return " ".join(s.replace("**", "").split())


def tsv(path: Path) -> list[dict]:
    """Rows of a tab-separated file with a header; blank lines and `#` comments are skipped."""
    if not path.is_file():
        return []
    lines = [
        ln
        for ln in path.read_text().splitlines()
        if ln.strip() and not ln.startswith("#")
    ]
    return list(
        csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE, restval="")
    )


def bullet_id(day: str, text: str) -> str:
    return hashlib.sha1(f"{day}\n{norm(text)}".encode()).hexdigest()[:8]


def load_log(folder: Path) -> list[dict]:
    """The log in date order (file order within a day), each line with an `id` that survives a re-harvest."""
    f = folder / "log.jsonl"
    if not f.is_file():
        raise ReleasesError(f"{f} is missing (the harvest step writes it)")
    out, seen = [], {}
    for n, line in enumerate(f.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            i = bullet_id(row["date"], row["text"])
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise ReleasesError(f"{f}:{n}: {type(e).__name__} {e}") from e
        seen[i] = seen.get(i, 0) + 1
        out.append(row | {"id": i if seen[i] == 1 else f"{i}-{seen[i]}", "line": n})
    if not out:
        raise ReleasesError(f"{f} has no lines")
    return sorted(out, key=lambda x: x["date"])


@dataclass(frozen=True)
class Product:
    slug: str
    folder: Path  # <subject>/releases
    cfg: dict
    bullets: list[dict]
    features: list[dict]
    edges: list[dict]
    overrides: dict[tuple[str, str], str]
    also: dict[
        str, list[tuple[str, str]]
    ]  # bullet id -> (feature, move) beyond the main one

    @property
    def name(self) -> str:
        return self.cfg["product"]["name"]

    @property
    def users(self) -> dict[str, list[str]]:
        return self.cfg["users"]

    def rows(self, name: str) -> list[dict]:
        return tsv(self.folder / name)

    @classmethod
    def load(cls, subject: Path | str) -> Product:
        subject = Path(subject).resolve()
        folder = subject / "releases"
        f = folder / "config.toml"
        if not f.is_file():
            raise ReleasesError(f"{f} is missing (run `teardown-kit releases init`)")
        try:
            cfg = tomllib.loads(f.read_text())
        except tomllib.TOMLDecodeError as e:
            raise ReleasesError(f"{f}: {e}") from e
        for k in ("product", "users"):
            if not cfg.get(k):
                raise ReleasesError(f"{f}: `{k}` is missing or empty")
        if not cfg["product"].get("name"):
            raise ReleasesError(f"{f}: [product] has no `name`")
        features = tsv(folder / "features.tsv")
        for row in features:
            for k in ("users", "jobs", "backlog"):
                row[k] = [v.strip() for v in row.get(k, "").split(",") if v.strip()]
        overrides = {
            (r["id"], r["field"]): r["value"] for r in tsv(folder / "overrides.tsv")
        }
        also: dict[str, list[tuple[str, str]]] = {}
        for r in tsv(folder / "also.tsv"):
            also.setdefault(r["id"], []).append((r["feature"], r["move"]))
        return cls(
            subject.name,
            folder,
            cfg,
            load_log(folder),
            features,
            tsv(folder / "edges.tsv"),
            overrides,
            also,
        )


# ---------------------------------------------------------------------- checks
def _raw_text(path: Path) -> str:
    """A raw snapshot as text. JSON is read as its strings, so that escapes (`\\n`, `\\u2022`) do not hide a quote."""
    text = path.read_text(errors="replace")
    if path.suffix != ".json":
        return norm(text)
    out: list[str] = []

    def walk(v) -> None:
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk(json.loads(text))
    return norm("\n".join(out))


def _verbatim(text: str, raw: str) -> bool:
    """The text is in the page, or is a title and a description joined by ": " that are each in the page."""
    text = norm(text)
    if text in raw:
        return True
    parts = text.split(": ")
    return any(
        ": ".join(parts[:i]) in raw and ": ".join(parts[i:]) in raw
        for i in range(1, len(parts))
    )


def _is_date(s) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d\d-\d\d", s)) and bool(date.fromisoformat(s))
    except (ValueError, TypeError):
        return False


def check_log(p: Product) -> list[str]:
    out: list[str] = []
    raws: dict[str, str | None] = {}
    for b in p.bullets:
        at = f"log.jsonl:{b['line']}"
        if not _is_date(b.get("date")):
            out.append(f"{at}: date {b.get('date')!r} is not YYYY-MM-DD")
        if b.get("precision") not in ("day", "month"):
            out.append(f"{at}: precision {b.get('precision')!r} is not day or month")
        elif b["precision"] == "month" and not str(b.get("date")).endswith("-01"):
            out.append(f"{at}: a month-precision date must be day 01, not {b['date']}")
        for k in ("text", "url", "raw"):
            if not str(b.get(k) or "").strip():
                out.append(f"{at}: `{k}` is empty")
        if not isinstance(b.get("section"), str):
            out.append(f"{at}: `section` is missing (empty string when there is none)")
        rel = str(b.get("raw") or "")
        if not rel:
            continue
        if rel not in raws:
            f = (p.folder / rel).resolve()
            ok = f.is_relative_to(p.folder / "raw") and f.is_file()
            try:
                raws[rel] = _raw_text(f) if ok else None
            except ValueError as e:
                raws[rel] = None
                out.append(f"{rel}: not valid JSON ({e})")
        raw = raws[rel]
        if raw is None:
            out.append(f"{at}: raw file {rel!r} is not a readable file under raw/")
        elif not _verbatim(str(b.get("text") or ""), raw):
            out.append(f"{at}: text is not verbatim in {rel}: {str(b['text'])[:80]!r}")
    return out


def check_data(p: Product, jobs=None, backlog=None) -> list[str]:
    """The hand-written files against the tree, the log and (when a portfolio is given) its job and backlog ids."""
    out: list[str] = []
    ids = {b["id"] for b in p.bullets}
    keys = [f.get("key", "") for f in p.features]
    users = p.users
    for k in ("stages", "capabilities"):
        if k in p.cfg:
            out.append(
                f"config.toml: `{k}` is no longer read (the tree is shared): delete it"
            )
    for k in {k for k in keys if keys.count(k) > 1}:
        out.append(f"features.tsv: key {k!r} is used twice")
    for f in p.features:
        k = f.get("key", "")
        at = f"features.tsv {k!r}"
        if not KEY.fullmatch(k) or area(k) not in AREAS:
            out.append(
                f"{at}: key must be branch.area or branch.area.leaf, with branch.area from tree.toml"
            )
        elif k == area(k) and any(x.startswith(k + ".") for x in keys):
            out.append(
                f"{at}: an area is either one feature or split into leaves, not both"
            )
        if not f["users"] or set(f["users"]) - set(users):
            out.append(f"{at}: users {f['users']} must be keys of config [users]")
        if not f.get("name") or not f.get("what"):
            out.append(f"{at}: name and what are needed")
        if jobs is not None and set(f["jobs"]) - set(jobs):
            out.append(f"{at}: unknown job {sorted(set(f['jobs']) - set(jobs))}")
        if backlog is not None and set(f["backlog"]) - set(backlog):
            out.append(
                f"{at}: unknown backlog item {sorted(set(f['backlog']) - set(backlog))}"
            )
    for e in p.edges:
        if e.get("from") not in keys or e.get("to") not in keys or not e.get("rel"):
            out.append(f"edges.tsv: {e} must join two feature keys with a verb")
    allowed = {
        "cap": set(AREAS),
        "persona": set(users) | {"all"},
        "type": set(TYPES),
        "feature": set(keys),
        "move": set(MOVES),
    }
    for (i, field), value in p.overrides.items():
        if i not in ids:
            out.append(f"overrides.tsv: {i} is not a bullet in the log")
        if field not in allowed or value not in allowed[field]:
            out.append(f"overrides.tsv: {i} {field}={value!r} is not allowed")
    for i, rows in p.also.items():
        if i not in ids:
            out.append(f"also.tsv: {i} is not a bullet in the log")
        if len({f for f, _ in rows}) != len(rows):
            out.append(f"also.tsv: {i} names a feature twice")
        for f, m in rows:
            if f not in keys or m not in MOVES or m == "routine":
                out.append(
                    f"also.tsv: {i} {f!r} {m!r} needs a feature key and a change word other than routine"
                )
    for r in p.rows("hand.tsv"):
        if (
            r.get("id") not in ids
            or r.get("cap") not in AREAS
            or r.get("persona") not in allowed["persona"]
            or r.get("type") not in TYPES
        ):
            out.append(f"hand.tsv: bad row {r}")
    for r in p.rows("milestones.tsv"):
        bad = [i for i in r.get("ids", "").split(",") if i not in ids]
        if bad or r.get("cap") not in AREAS or not r.get("title"):
            out.append(f"milestones.tsv: bad row (unknown ids {bad}) {r}")
    for r in p.rows("eras.tsv"):
        if not (_is_date(r.get("from")) and _is_date(r.get("to")) and r.get("name")):
            out.append(f"eras.tsv: bad row {r}")
    return out


# ---------------------------------------------------------------------- built products
def graphs(subjects_root: Path, extra: Sequence[Path] = ()) -> list[tuple[Path, dict]]:
    """(subject folder, graph.json) of every built product: the folders in `extra` first, in order, then the others under
    `subjects_root`."""
    found: dict[Path, dict] = {}
    others = sorted(d for d in subjects_root.glob("*") if d.is_dir())
    for d in [*extra, *others]:
        d = d.resolve()
        f = d / "releases" / "graph.json"
        if d not in found and f.is_file():
            g = json.loads(f.read_text())
            if g.get("meta", {}).get(
                "tree"
            ):  # built before the shared tree: rebuild it
                found[d] = g
    return list(found.items())
