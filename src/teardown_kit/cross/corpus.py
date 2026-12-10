"""Read the finished teardowns (read-only) into one shape. A subject whose file is absent is skipped, never guessed.

  claims(s)         id -> {quote, url, origin 'vendor'|'tp', set, grade}  every claims* directory except dropped, pre-dedup and off-axis copies
  patterns(s)       rows of out/replicate/patterns.jsonl, or (portfolio.toml [subject.derive_patterns]) derived from the briefs' UX-choice lists
  decisions(s)      rows of out/replicate/decisions.jsonl, any legacy layout, through `teardown_kit.decisions.normalise`
  reviews(s)        'file#line' -> review row of evidence/reviews-3p
  picture_origin    'stated' | 'mockup' | 'tp' for a picture path, from the subject's own rules in portfolio.toml (never guessed)

What is specific to a subject lives in `portfolio.toml`, not here: where its files are, which claim sets are third-party, which
pictures are the vendor's own, how its patterns are derived when it has no patterns file.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from teardown_kit import decisions as dec
from teardown_kit.cross.portfolio import Portfolio, Subject

# a subject's own stamp word on a decision row -> the kit's stamp kind
STAMP_WORDS = {
    "STATED": "stated",
    "MOCK-UP": "mockup",
    "THIRD-PARTY": "tp",
    "THIRD-PARTY LIVE": "tp",
    "OUR READ": "read",
}
FRAME = re.compile(
    r"(?:^|[/-])([\w-]{11})-(\d{5,6})\.jpg$"
)  # `<video id>-<time>.jpg`, the kit's frame file name


def rd(path: Path) -> list[dict]:
    """Rows of one .jsonl file, or of every .jsonl in a directory (duplicate logs skipped); a missing path has no rows."""
    p = Path(path)
    files = [p] if p.is_file() else sorted(p.glob("*.jsonl"))
    return [
        json.loads(ln)
        for f in files
        if not f.name.endswith(".dups.jsonl")
        for ln in f.read_text().splitlines()
        if ln.strip()
    ]


def norm(t) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def short_title(text: str, n: int = 84) -> str:
    t = norm(text).split(". ")[0].rstrip(".")
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def claim_ids_in(text: str) -> list[str]:
    return re.findall(r"\[c:([^\]\s]+)\]", text or "")


class Corpus:
    """Every subject's evidence, loaded on first use and kept. `problems` collects what the loaders found wrong in a subject's own files."""

    def __init__(self, p: Portfolio):
        self.p = p
        self.problems: list[str] = []
        self._memo: dict = {}

    def _once(self, key, fn):
        if key not in self._memo:
            self._memo[key] = fn()
        return self._memo[key]

    def sub(self, s: str) -> Subject:
        return self.p.subject(s)

    # ------------------------------------------------------------------ claims
    def claims(self, s: str) -> dict[str, dict]:
        return self._once(("claims", s), lambda: self._claims(self.sub(s)))

    def _claims(self, sub: Subject) -> dict[str, dict]:
        c = sub.cfg
        skip = set(c.get("claim_skip", ["claims", "claims-offaxis"]))
        marker = c.get("third_party_marker", "3p")
        out: dict[str, dict] = {}
        for d in sorted(sub.path.glob(c.get("claims", "evidence/claims*"))):
            if not d.is_dir() or d.name.endswith("-dropped") or d.name in skip:
                continue
            for r in rd(d):
                out[r["id"]] = {
                    "quote": norm(r["quote"]),
                    "url": r["source_url"],
                    "origin": "tp" if marker in d.name else "vendor",
                    "set": d.name,
                    "grade": r.get("grade"),
                }
        for v in (
            out.values()
        ):  # a set that mixes vendor pages with posts by others: the host decides
            rx = c.get("claim_vendor_urls", {}).get(v["set"])
            if rx and not re.search(rx, v["url"]):
                v["origin"] = "tp"
        return out

    # ------------------------------------------------------------------ pictures
    def video_origin(self, s: str) -> dict[str, str]:
        """YouTube video id -> 'vendor' | 'tp' from the subject's own source lists (never from a file name)."""

        def load():
            sub = self.sub(s)
            pats = sub.cfg.get(
                "video_sources", ["evidence/sources-video*", "evidence/sources-mobile*"]
            )
            out = {}
            for d in sorted(
                {d for pat in pats for d in sub.path.glob(pat) if d.is_dir()}
            ):
                for r in rd(d):
                    m = re.search(r"[?&]v=([\w-]{11})", r.get("url", ""))
                    if m:
                        out[m.group(1)] = (
                            "tp"
                            if r.get("origin") == "third_party" or d.name.endswith("3p")
                            else "vendor"
                        )
            return out

        return self._once(("video", s), load)

    def registry(self, s: str) -> dict[str, tuple]:
        """picture file -> (origin or None, kind, source video) from the subject's classified-screens lists (later lists win)."""

        def load():
            sub = self.sub(s)
            out = {}
            for r in sub.cfg.get("registry", []):
                for rec in rd(sub.path / r["dir"]):
                    out[rec["file"]] = (
                        r.get("origin"),
                        rec.get("kind"),
                        rec.get("source_video"),
                    )
            return out

        return self._once(("registry", s), load)

    def picture_origin(self, s: str, path: str) -> str:
        """'stated' (the vendor's own app, tour, video, demo, store art), 'mockup' (a picture on its website) or 'tp' (not the vendor):
        the first `[[subject.picture]]` rule of portfolio.toml that matches. A picture no rule covers raises, it is never guessed."""
        vo = self.video_origin(s)
        reg = self.registry(s).get(path)
        m = FRAME.search(path)
        vid = m.group(1) if m else None
        for r in self.sub(s).cfg.get("picture", []):
            if "prefix" in r and not path.startswith(r["prefix"]):
                continue
            if "contains" in r and r["contains"] not in path:
                continue
            if "regex" in r and not re.search(r["regex"], path):
                continue
            if "listed" in r and bool(reg) != r["listed"]:
                continue
            if "listed_origin" in r and (reg or (None,))[0] != r["listed_origin"]:
                continue
            if "listed_kind" in r and (reg or (None, None))[1] != r["listed_kind"]:
                continue
            if "frame" in r and not (vid if r["frame"] is True else vid in vo):
                continue  # frame = true: the name is a frame's; frame = "known": and its video is in a source list
            if r["origin"] != "video":
                return r["origin"]
            if vid not in vo:
                raise ValueError(f"{s}: frame {path}: video {vid} is in no source list")
            return "tp" if vo[vid] == "tp" else "stated"
        raise ValueError(f"{s}: no origin rule for picture {path}")

    # ------------------------------------------------------------------ patterns
    def patterns(self, s: str) -> list[dict]:
        return self._once(("patterns", s), lambda: self._patterns(self.sub(s)))

    def _patterns(self, sub: Subject) -> list[dict]:
        f = sub.path / sub.cfg.get("patterns", "out/replicate/patterns.jsonl")
        if not f.exists():
            return self._derive(sub) if "derive_patterns" in sub.cfg else []
        return [
            {"key": f"{sub.key}:{r['id']}", "subject": sub.key, "id": r["id"], "derived": False, "title": r.get("title") or short_title(r["what_it_does"]),
             "what": r["what_it_does"], "effort": r.get("effort"), "claims": list(r["why_it_works"]), "screens": list(r["screens"])}
            for r in rd(f)
        ]  # fmt: skip

    def _derive(self, sub: Subject) -> list[dict]:
        """Each numbered item of the briefs' 'UX choices' section becomes one pseudo-pattern (`<prefix>-<flow code>-<nn>`): title = the bold lead,
        what = the item's text, claims and screens parsed from it. Nothing is added; parse problems go to `problems`."""
        d = sub.cfg["derive_patterns"]
        claims, out = self.claims(sub.key), []
        for flow, tag in d["flows"].items():
            brief = f"{d.get('briefs', 'briefs')}/{flow}.md"
            text = (sub.path / brief).read_text()
            m = re.search(
                r"## " + re.escape(d["section"]) + r"\n(.*?)\n## ", text, re.DOTALL
            )
            if not m:
                raise ValueError(f"{sub.key} {brief}: no '{d['section']}' section")
            for n, body in re.findall(
                r"^(\d+)\. (.*?)(?=^\d+\. |\Z)", m.group(1), re.DOTALL | re.MULTILINE
            ):
                body = body.strip()
                tm = re.match(r"\*\*(.+?)\*\*", body)
                title = (
                    norm(
                        re.sub(
                            r"\s*\((?:shown|stated|vendor)[^)]*\)\.?\s*$",
                            "",
                            tm.group(1),
                        ).rstrip(".")
                    )
                    if tm
                    else short_title(body)
                )
                ids = claim_ids_in(body)
                if bad := [i for i in ids if i not in claims]:
                    self.problems.append(
                        f"{sub.key}/{brief} UX choice {n}: claim id(s) {', '.join(sorted(set(bad)))} are cited but not in any claims directory"
                    )
                shots = []
                for ref in re.findall(
                    r"`?((?:"
                    + re.escape(d.get("screens", "corpus/screens"))
                    + r"/)?[\w-]+\.(?:jpg|png))`?",
                    body,
                ):
                    p = (
                        ref
                        if "/" in ref
                        else f"{d.get('screens', 'corpus/screens')}/{ref}"
                    )
                    if p not in shots:
                        shots.append(p)
                ok = []
                for p in shots:
                    if (sub.path / p).is_file():
                        ok.append(p)
                    else:
                        self.problems.append(
                            f"{sub.key}/{brief} UX choice {n}: screen {p} is cited but not on disk"
                        )
                pid = f"{d['id_prefix']}-{tag}-{int(n):02d}"
                out.append({"key": f"{sub.key}:{pid}", "subject": sub.key, "id": pid, "derived": True, "title": title, "what": norm(re.sub(r"\[c:[^\]]+\]|`[^`]*`", "", body)),
                            "effort": None, "claims": [i for i in dict.fromkeys(ids) if i in claims], "screens": ok})  # fmt: skip
        return out

    # ------------------------------------------------------------------ decisions
    def lens_terms(self) -> dict[str, dict]:
        """'<lens file>:<term id>' -> {lens, id, name, definition} from the lens yml files."""

        def load():
            out = {}
            for f in sorted(self.p.lenses.glob("*.yml")):
                for t in (yaml.safe_load(f.read_text()) or {}).get("terms", []):
                    out[f"{f.stem}:{t['id']}"] = {
                        "lens": f.stem,
                        "id": t["id"],
                        "name": t["name"],
                        "definition": norm(t["definition"]),
                    }
            return out

        return self._once(("lenses",), load)

    def _lens_file(self, name: str) -> str:
        """A lens as a subject wrote it ('learning design', 'product') -> a lens file stem when exactly one matches."""
        files = {t["lens"] for t in self.lens_terms().values()}
        x = (name or "").strip().lower().replace(" ", "-")
        if x in files:
            return x
        match = [k for k in files if k.startswith(x)]
        return match[0] if len(match) == 1 else x

    def decisions(self, s: str) -> list[dict]:
        return self._once(("decisions", s), lambda: self._decisions(self.sub(s)))

    def _decisions(self, sub: Subject) -> list[dict]:
        f = sub.path / sub.cfg.get("decisions", "out/replicate/decisions.jsonl")
        out = []
        for raw in rd(f):
            d = dec.normalise(raw)  # the kit's loader reads every legacy layout
            out.append({
                "key": f"{sub.key}:{d.id}", "subject": sub.key, "id": d.id,
                "title": (raw.get("title") or "").strip() or short_title(d.what, 70),  # a row without a title takes its first sentence
                "what": d.what, "why": d.why, "why_by": d.why_by, "seen": d.seen, "screen": d.screen,
                "box": raw["box"] if "box" in raw else raw.get("region"),  # as written: [] stays [] (no region marked)
                "claims": list(dict.fromkeys([*d.claims, *d.why_claims])),
                "lens": [f"{self._lens_file(t.lens)}:{t.term}" for t in d.lens if t.term],
                "lens_new": [t.new.name for t in d.lens if t.new],
                "patterns": d.patterns, "stamp": STAMP_WORDS.get(d.stamp or ""),
            })  # fmt: skip
        return out

    def decision_stamp(self, d: dict) -> str:
        """The stamp of what a decision rests on: the row's own when it carries one, UI text is the vendor's, else its picture's origin."""
        if d.get("stamp"):
            return d["stamp"]
        return (
            "stated"
            if d["seen"] == "string"
            else self.picture_origin(d["subject"], d["screen"])
        )

    # ------------------------------------------------------------------ reviews and files
    def reviews(self, s: str) -> dict[str, dict]:
        """'<file>#<line>' (1-based line) -> row, for the subject's reviews directory (tag files excluded)."""

        def load():
            sub = self.sub(s)
            out = {}
            d = sub.path / sub.cfg.get("reviews", "evidence/reviews-3p")
            for f in sorted(d.glob("*.jsonl")) if d.is_dir() else []:
                if f.name == "tags.jsonl":
                    continue
                for i, ln in enumerate(f.read_text().splitlines(), 1):
                    if ln.strip():
                        out[f"{f.name}#{i}"] = {
                            **json.loads(ln),
                            "file": f.name,
                            "line": i,
                        }
            return out

        return self._once(("reviews", s), load)

    def text_lines(self, s: str, rel: str) -> list[str]:
        p = self.sub(s).path / rel
        return p.read_text().splitlines() if p.exists() else []

    def quote_in(self, s: str, rel: str, q: str) -> int:
        """1-based line of the first line of file `rel` that holds the quote (white space and case folded), else 0; a quote over several lines matches the whole text."""
        q = norm(q).lower()
        lines = self.text_lines(s, rel)
        for i, ln in enumerate(lines, 1):
            if q in norm(ln).lower():
                return i
        return 1 if q and q in norm(" ".join(lines)).lower() else 0

    def available(self, kind: str) -> list[str]:
        """Subjects that have the file kind ('decisions' needs the jsonl; 'patterns' counts a subject by its derived rows too)."""
        return [
            s
            for s in self.p.order
            if (self.decisions(s) if kind == "decisions" else self.patterns(s))
        ]
