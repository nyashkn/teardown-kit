"""`portfolio.toml`: which finished teardowns to compare, how to read each, and who the reader's product is.

```toml
[portfolio]
title = "Three teardowns, one backlog"      # the overview's h1 (default: "<N> teardowns, one backlog")
deck = "..."                                 # one line under it
audience = "for classroom teachers"           # optional tail of the first reading paragraph
product_name = "Acme"                        # the reader's product; "" says "the product"
version_key = "version"                      # the field that holds "what we would build": backlog.toml, backlog.jsonl
fit_parts = [{ key = "offline", label = "Works offline" }]    # 0-2 each; [] scores no fit
type_notes = [{ field = "note_a", key = "a", label = "A" }]   # per-type notes in grid.toml, written under `notes_key`
notes_key = "product"
headline_measure = "id"                      # a [[measure]] shown on the overview
lenses = "../lenses"                         # lens yml folder (default: the kit's)

[paths]                                      # all relative to this folder; these are the defaults
data = "data"   out = "out"   site = "out/site"   findings = "docs/findings.md"

[[link]]                                     # a page built by others, shown on the overview; href is relative to the site folder
href = "../../feedback/feedback.html"   title = "User feedback"   blurb = "One line"   tab = "Comments"   # tab: also in the tab bar

[[measure]]                                  # a count anyone can re-run over every subject's claims
id = "id"   pattern = "regex"   text = "{n} of {total} claims in the {count} teardowns say ..."

[[subject]]                                  # one per finished teardown, in the order the pages show them
key = "alpha"   name = "Alpha"   short = "AL"   path = "../alpha"
# optional adapters, all relative to the subject folder (defaults in parentheses):
#   claims = "evidence/claims*"  claim_skip = ["claims", "claims-offaxis"]  third_party_marker = "3p"
#   claim_vendor_urls = { claims-manual = "host-regex" }   (claims of that set are vendor only when the url matches)
#   patterns = "out/replicate/patterns.jsonl"  decisions = "out/replicate/decisions.jsonl"  reviews = "evidence/reviews-3p"
#   video_sources = ["evidence/sources-video*", "evidence/sources-mobile*"]
#   [subject.derive_patterns]  briefs, section, id_prefix, screens, flows   (patterns from briefs when there is no file)
#   [[subject.registry]]  dir, origin     (classified-screens lists: picture file -> origin, kind)
#   [[subject.picture]]   prefix | contains | regex | listed | listed_origin | listed_kind | frame, origin
```

Also read, as in a subject's `site.toml`: `[stamp.label]`, `[stamp.definition]`, `[stamp.where]` and `[palette.light|dark]`;
and `[control."<weights path>"]` for the label and hint of a Re-weight control.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path


def numword(n: int) -> str:
    """0 to 12 in words, else the digits: 'the four teardowns' reads better than 'the 4 teardowns'."""
    return (
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
        ][n]
        if 0 <= n <= 12
        else str(n)
    )


class PortfolioError(Exception):
    """A portfolio input is missing or inconsistent; the message names the file and the field."""


@dataclass(frozen=True)
class Subject:
    key: str
    name: str
    short: str
    path: Path
    cfg: dict


@dataclass(frozen=True)
class Portfolio:
    root: Path
    cfg: dict
    subjects: tuple[Subject, ...]

    @classmethod
    def load(cls, root: Path | str = ".") -> Portfolio:
        root = Path(root)
        f = root / "portfolio.toml" if root.is_dir() else root
        if not f.is_file():
            raise PortfolioError(f"{f} is missing (run `teardown-kit cross init`)")
        cfg = tomllib.loads(f.read_text())
        root = f.parent
        subs = []
        for i, s in enumerate(cfg.get("subject", [])):
            for k in ("key", "name", "short", "path"):
                if not s.get(k):
                    raise PortfolioError(f"{f}: [[subject]] {i + 1} has no `{k}`")
            path = (root / s["path"]).resolve()
            if not path.is_dir():
                raise PortfolioError(
                    f"{f}: subject {s['key']} path {path} is not a folder"
                )
            subs.append(Subject(s["key"], s["name"], s["short"], path, s))
        if len(subs) < 2:
            raise PortfolioError(
                f"{f}: a comparison needs at least two [[subject]] entries"
            )
        for what in ("key", "short"):
            seen = [getattr(s, what) for s in subs]
            if len(set(seen)) != len(seen):
                raise PortfolioError(f"{f}: two subjects share a {what}")
        p = cls(root, cfg, tuple(subs))
        keys = [k["key"] for k in p.fit_parts]
        if len(set(keys)) != len(keys):
            raise PortfolioError(f"{f}: fit_parts repeats a key")
        return p

    # ------------------------------------------------------------------ the reader's product
    @property
    def _p(self) -> dict:
        return self.cfg.get("portfolio", {})

    @property
    def product(self) -> str:
        """The product's name as prose: `Acme`, or `the product` when none is set."""
        return self._p.get("product_name") or "the product"

    @property
    def product_s(self) -> str:
        return (
            f"{self._p['product_name']}'s"
            if self._p.get("product_name")
            else "the product's"
        )

    @property
    def version_key(self) -> str:
        return self._p.get("version_key", "version")

    @property
    def fit_parts(self) -> list[dict]:
        return list(self._p.get("fit_parts", []))

    @property
    def fit_max(self) -> int:
        return 2 * len(self.fit_parts)

    @property
    def type_notes(self) -> list[dict]:
        return list(self._p.get("type_notes", []))

    @property
    def notes_key(self) -> str:
        return self._p.get("notes_key", "notes")

    @property
    def count_word(self) -> str:
        return numword(len(self.subjects))

    @property
    def title(self) -> str:
        return (
            self._p.get("title")
            or f"{self.count_word.capitalize()} teardowns, one backlog"
        )

    @property
    def site_title(self) -> str:
        return (
            f"Cross-product teardown for {self._p['product_name']}"
            if self._p.get("product_name")
            else "Cross-product teardown"
        )

    @property
    def deck(self) -> str:
        return (
            self._p.get("deck")
            or f"Which product decisions have value for {self.product}, and what none of them offers."
        )

    @property
    def audience(self) -> str:
        return self._p.get("audience", "")

    @property
    def groups(self) -> list[str]:
        """The order of the decision-type groups, when portfolio.toml sets it (else the order they first appear in grid.toml, by id)."""
        return list(self._p.get("groups", []))

    @property
    def headline_measure(self) -> str:
        return self._p.get("headline_measure", "")

    @property
    def measures(self) -> dict[str, dict]:
        return {m["id"]: m for m in self.cfg.get("measure", [])}

    # ------------------------------------------------------------------ subjects
    @property
    def order(self) -> list[str]:
        return [s.key for s in self.subjects]

    @property
    def name(self) -> dict[str, str]:
        return {s.key: s.name for s in self.subjects}

    @property
    def short(self) -> dict[str, str]:
        return {s.key: s.short for s in self.subjects}

    def subject(self, key: str) -> Subject:
        return next(s for s in self.subjects if s.key == key)

    # ------------------------------------------------------------------ folders
    def _dir(self, key: str, default: str) -> Path:
        return self.root / self.cfg.get("paths", {}).get(key, default)

    @property
    def data(self) -> Path:
        return self._dir("data", "data")

    @property
    def out(self) -> Path:
        return self._dir("out", "out")

    @property
    def site(self) -> Path:
        return self._dir("site", "out/site")

    @property
    def findings(self) -> Path:
        return self._dir("findings", "docs/findings.md")

    @property
    def lenses(self) -> Path:
        if self._p.get("lenses"):
            return self.root / self._p["lenses"]
        for up in Path(__file__).resolve().parents:
            if (up / "lenses").is_dir() and list((up / "lenses").glob("*.yml")):
                return up / "lenses"
        raise PortfolioError(
            "no lenses/*.yml found; set [portfolio] lenses in portfolio.toml"
        )

    def data_file(self, name: str, required: bool = True) -> dict:
        f = self.data / name
        if not f.is_file():
            if required:
                raise PortfolioError(f"{f} is missing")
            return {}
        try:
            return tomllib.loads(f.read_text())
        except tomllib.TOMLDecodeError as e:
            raise PortfolioError(f"{f}: {e}") from e
