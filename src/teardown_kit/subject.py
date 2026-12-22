"""subject.yml -> Seed records, the harvest filter, and the prompts' subject context (pure; the CLI writes files)."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse

import yaml

from teardown_kit.contracts import Seed

LLMS = re.compile(r"/llms(-full)?\.txt$")


def seed_id(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:12]


def seeds_from_subject(text: str) -> list[Seed]:
    s = yaml.safe_load(text) or {}
    out = [Seed(id=seed_id(u), url=u) for u in s.get("seeds") or []]
    out += [
        Seed(id=seed_id(u), url=u, origin="third_party")
        for u in s.get("third_party") or []
    ]
    return out


def segments(meta: dict, params: dict) -> list[str]:
    """Segment names from `--param segments=a,b`, else subject.yml, where an entry is a name or a mapping."""
    given = params.get("segments")
    if isinstance(given, str):
        return given.split(",")
    return [
        str(
            s.get("id")
            or s.get("key")
            or s.get("slug")
            or s.get("name")
            or next(iter(s))
        )
        if isinstance(s, dict)
        else str(s)
        for s in meta.get("segments") or []
    ]


def _part(url: str) -> str:
    """The path and query of a URL: the host is not what a page-type rule matches."""
    u = urlparse(url)
    return u.path + (f"?{u.query}" if u.query else "")


def harvest(
    seeds: list[Seed], include: list[str] | None, exclude: list[str] | None
) -> tuple[list[Seed], list[Seed]]:
    """(pages to scrape, llms.txt files). `include` keeps only matching paths unless it is empty; `exclude` always
    drops. A rule is a regex over the path and query (SchoolAI's hard-coded blog/legal filter, now subject data)."""
    inc = [re.compile(r) for r in include or []]
    exc = [re.compile(r) for r in exclude or []]
    pages: list[Seed] = []
    llms: list[Seed] = []
    for s in seeds:
        part = _part(s.url)
        if LLMS.search(urlparse(s.url).path):
            llms.append(s)
        elif (not inc or any(r.search(part) for r in inc)) and not any(
            r.search(part) for r in exc
        ):
            pages.append(s)
    return pages, llms


def context(text: str) -> dict:
    """What a prompt may say about the subject: name, description, homepage, axis. Nothing product-specific is in code."""
    s = yaml.safe_load(text) or {}
    return {
        "subject": s.get("subject") or s.get("slug") or "the subject",
        "slug": s.get("slug"),
        "description": s.get("description") or "",
        "homepage": s.get("homepage") or "",
        "axis": s.get("axis") or "",
        "flows": s.get("flows") or [],
        "video_origins": s.get("video_origins") or {},
    }
