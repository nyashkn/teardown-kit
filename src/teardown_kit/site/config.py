"""The site's one input: a subject folder plus `site/site.toml`. Everything subject-specific is data in that folder.

`site.toml` describes where the site's inputs live and how the subject's own vocabulary maps onto the kit's four stamps:

  [subject]      name, title, as-of, the `<owner> version` column label, and the sections of prose the pages show
  [[origin]]     a claim origin (the directory a claim lives in, and its assignment), in legend order
  [stamp.*]      origin -> stamp kind, and the label overrides of the four kinds (STATED, MOCK-UP, THIRD-PARTY, OUR READ)
  [[picture]]    a source of pictures (records, web images, video frames, storylane demos) and its origin rules
  [paths]        evidence/, out/, corpus/ (relative to the subject folder)
  [videos]       the source lists a video's origin is read from
  [picks]        best.jsonl files, the frame dirs, and the origin names a pick uses
  [decisions]    actor/screen/element labels, the result-screen set and the minimum share
  [lenses]       the lens files (default: the kit's `lenses/*.yml`)
  [palette]      light and dark CSS variables (everything is overridable, nothing is required)

The pages, content text, map, collisions and decisions are separate TOML files next to `site.toml`; they are read with
`content.toml`, `map.toml`, `collisions.toml` and `decisions.toml`. A missing page file disables its page. Cross-product
tooling (the re-weighting page) is not part of the site kit.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

PAGES = (
    "index",
    "map",
    "journeys",
    "stages",
    "patterns",
    "decisions",
    "collisions",
    "distribution",
    "gaps",
    "evidence",
    "gallery",
    "method",
    "mobile",
)
STAMPS = ("stated", "mockup", "tp", "read")
DEFAULT_LABELS = {
    "stated": "STATED",
    "mockup": "MOCK-UP",
    "tp": "THIRD-PARTY",
    "read": "OUR READ",
}


class SiteError(Exception):
    """A site input is missing or inconsistent; the message names the file and the field."""


@dataclass(frozen=True)
class ClaimSet:
    dir: str
    assign: tuple[str, ...] = ()
    medium: str = "page"


@dataclass(frozen=True)
class Origin:
    key: str
    label: str
    sets: tuple[ClaimSet, ...]
    toml: dict


@dataclass(frozen=True)
class Rule:
    prefix: str = ""
    suffix: str = ""
    url_contains: str = ""
    origin: str = ""
    demo: bool = False

    def matches(self, key: str, url: str) -> bool:
        return (
            (not self.prefix or key.startswith(self.prefix))
            and (not self.suffix or key.endswith(self.suffix))
            and (not self.url_contains or self.url_contains in url)
        )


@dataclass(frozen=True)
class PictureSource:
    kind: str  # records | web | frames | storylane | extra
    dir: str = ""
    dirs: tuple[str, ...] = ()
    glob: str = ""
    records: str = ""
    key: str = "{id}"
    origin: str = ""
    label: str = "url"  # url | caption | none
    caption_strip: str = ""
    pack_path: str = ""
    match: str = ""
    rules: tuple[Rule, ...] = ()


@dataclass(frozen=True)
class ClaimSource:
    """A claim set whose origin is decided by the source URL instead of the directory (manual or mobile sets)."""

    dir: str
    default: str
    rules: tuple[tuple[str, str], ...] = ()


@dataclass
class Config:
    subject_dir: Path
    site_dir: Path
    toml: dict
    subject: dict
    origins: tuple[Origin, ...]
    claim_kind: dict[str, str]
    picture_kind: dict[str, str]
    stamp_labels: dict[str, str]
    pictures: tuple[PictureSource, ...]
    evidence: Path
    out: Path
    corpus: Path
    content_path: Path
    map_path: Path | None
    collisions_path: Path | None
    decisions_path: Path | None
    mobile_path: Path | None
    pages: tuple[str, ...]
    videos: dict
    picks: dict
    decisions_cfg: dict
    lens_dir: Path
    palette: dict

    # ---------------------------------------------------------------- loading
    @classmethod
    def load(cls, subject_dir: Path, site_dir: Path | None = None) -> Config:
        subject_dir = subject_dir.resolve()
        site_dir = (site_dir or subject_dir / "site").resolve()
        f = site_dir / "site.toml"
        if not f.is_file():
            raise SiteError(
                f"{f} is missing: scaffold the site with the kit's `template/site/` (see docs/site-guide.md)"
            )
        t = tomllib.loads(f.read_text())
        subj = t.get("subject", {})
        if not subj.get("name") or not subj.get("title"):
            raise SiteError(f"{f}: [subject] needs `name` and `title`")
        paths = t.get("paths", {})
        ev = subject_dir / paths.get("evidence", "evidence")
        out = subject_dir / paths.get("out", "out")
        corpus = subject_dir / paths.get("corpus", "corpus")
        origins = tuple(_origin(k, v, f) for k, v in _tables(t, "origin", f))
        if not origins:
            raise SiteError(
                f"{f}: at least one [[origin]] is required (the claim sets the site cites)"
            )
        keys = [o.key for o in origins]
        if len(set(keys)) != len(keys):
            raise SiteError(f"{f}: an origin key repeats: {keys}")
        stamp = t.get("stamp", {})
        claim_kind = dict(stamp.get("claim", {}))
        picture_kind = dict(stamp.get("picture", {}))
        for o in keys:
            if o not in claim_kind:
                raise SiteError(f"{f}: [stamp.claim] has no kind for origin {o!r}")
        for k in set(claim_kind.values()) | set(picture_kind.values()):
            if k not in STAMPS:
                raise SiteError(f"{f}: stamp kind {k!r} is not one of {STAMPS}")
        labels = {**DEFAULT_LABELS, **t.get("stamp", {}).get("label", {})}
        pictures = tuple(_picture(x, i, f) for i, x in enumerate(t.get("picture", [])))
        for p in pictures:
            if p.origin not in picture_kind:
                raise SiteError(
                    f"{f}: picture source {p.kind!r} uses origin {p.origin!r}, which has no [stamp.picture] kind"
                )
            for r in p.rules:
                if r.origin not in picture_kind:
                    raise SiteError(
                        f"{f}: picture rule origin {r.origin!r} has no [stamp.picture] kind"
                    )
        pages = tuple(t.get("pages", {}).get("order", PAGES))
        unknown = [p for p in pages if p not in PAGES]
        if unknown:
            raise SiteError(f"{f}: unknown page(s) {unknown}; known: {PAGES}")
        lens_dir = (
            Path(t.get("lenses", {}).get("dir", ""))
            if t.get("lenses", {}).get("dir")
            else _find_lenses()
        )
        if not lens_dir.is_absolute():
            lens_dir = (site_dir / lens_dir).resolve()
        cfg = cls(
            subject_dir=subject_dir,
            site_dir=site_dir,
            toml=t,
            subject=subj,
            origins=origins,
            claim_kind=claim_kind,
            picture_kind=picture_kind,
            stamp_labels=labels,
            pictures=pictures,
            evidence=ev,
            out=out,
            corpus=corpus,
            content_path=site_dir / _name(t.get("content"), "content.toml"),
            map_path=_maybe(site_dir, _name(t.get("map"), "map.toml")),
            collisions_path=_maybe(
                site_dir, _name(t.get("collisions"), "collisions.toml")
            ),
            decisions_path=_maybe(
                site_dir, _name(t.get("decisions"), "decisions.toml")
            ),
            mobile_path=_maybe(site_dir, _name(t.get("mobile"), None)),
            pages=pages,
            videos=t.get("videos", {}),
            picks=t.get("picks", {}),
            decisions_cfg=t.get("decisions", {}),
            lens_dir=lens_dir,
            palette=t.get("palette", {}),
        )
        if not cfg.content_path.is_file():
            raise SiteError(
                f"{cfg.content_path} is missing: the site's page text and steps live there"
            )
        if "map" in pages and not cfg.map_path:
            raise SiteError(
                f'{f}: the `map` page is enabled but there is no map = "map.toml" and no map.toml next to it'
            )
        if "decisions" in pages and not cfg.decisions_path:
            raise SiteError(
                f"{f}: the `decisions` page is enabled but there is no decisions.toml"
            )
        return cfg

    # ---------------------------------------------------------------- convenience
    @property
    def origin_keys(self) -> tuple[str, ...]:
        return tuple(o.key for o in self.origins)

    @property
    def labels(self) -> dict[str, str]:
        return {o.key: o.label for o in self.origins}

    def rel(self, p: Path) -> str:
        try:
            return str(p.resolve().relative_to(self.subject_dir))
        except ValueError:
            return str(p)

    def read_toml(self, p: Path, what: str) -> dict:
        if not p.is_file():
            raise SiteError(f"{what} {p} is missing")
        return tomllib.loads(p.read_text())


def _tables(t: dict, key: str, f: Path):
    v = t.get(key, [])
    if not isinstance(v, list):
        raise SiteError(f"{f}: [[{key}]] must be an array of tables")
    return enumerate(v) if key == "picture" else ((x.get("key"), x) for x in v)


def _origin(k, v, f: Path) -> Origin:
    if not k:
        raise SiteError(f"{f}: an [[origin]] has no key")
    sets = tuple(
        ClaimSet(s["dir"], _strs(s.get("assign")), s.get("medium", "page"))
        for s in v.get("sets", [])
    )
    if not sets and not v.get("by_url"):
        raise SiteError(
            f"{f}: origin {k!r} has no [[origin.sets]] (the claim directories it reads)"
        )
    return Origin(k, v.get("label", k), sets, v)


def _picture(x: dict, i: int, f: Path) -> PictureSource:
    kind = x.get("kind")
    if kind not in ("records", "web", "frames", "storylane", "extra"):
        raise SiteError(
            f"{f}: picture source {i} has kind {kind!r}; one of records | web | frames | storylane | extra"
        )
    rules = tuple(
        Rule(
            r.get("prefix", ""),
            r.get("suffix", ""),
            r.get("url_contains", ""),
            r.get("origin", ""),
            bool(r.get("demo")),
        )
        for r in x.get("rules", [])
    )
    return PictureSource(
        kind=kind,
        dir=x.get("dir", ""),
        dirs=tuple(x.get("dirs", [])),
        glob=x.get("glob", ""),
        records=x.get("records", ""),
        key=x.get("key", "{id}"),
        origin=x.get("origin", ""),
        label=x.get("label", "url"),
        caption_strip=x.get("caption_strip", ""),
        pack_path=x.get("pack_path", ""),
        match=x.get("match", ""),
        rules=rules,
    )


def _name(v, default):
    """A file name, unless the key is a config table (e.g. [decisions]) or absent."""
    return v if isinstance(v, str) else default


def _strs(v) -> tuple[str, ...]:
    return (v,) if isinstance(v, str) else tuple(v or ())


def _maybe(root: Path, name: str | None) -> Path | None:
    if not name:
        return None
    p = root / name
    return p if p.is_file() else None


def _find_lenses() -> Path:
    p = Path(__file__).resolve()
    for up in p.parents:
        d = up / "lenses"
        if d.is_dir() and list(d.glob("*.yml")):
            return d
    raise SiteError("no lenses/*.yml found; set [lenses] dir in site.toml")
