"""Web screenshot provider: capture (Seed -> Screen). Leaf: registers on import.

One `firecrawl scrape --full-page-screenshot --format images --json` per page gives the full-page screenshot, the
page's <img> list and og:image. Per page we keep: the full page (JPEG), the above-the-fold crop, fixed-height
sections of the full page (mock-ups drawn in HTML/CSS exist only there), and every distinct page image
>= min_width px wide (srcset variants collapse to the widest webp/png/jpg; avif/svg are skipped).
A failed or soft-404 page is a gap record, never an absence (ADR 0005). Rate limit (~10 scrapes/min) is handled by
firecrawl._run; run with --workers 1.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlparse

from teardown_kit.contracts import Screen, Seed
from teardown_kit.providers._screen_media import crop_jpg, dims, sha
from teardown_kit.providers.firecrawl import SOFT_404, _run
from teardown_kit.registry import register

OK_EXT = {
    ".webp",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
}  # avif/svg: classifier cannot read them
HINT = re.compile(r"-(\d{3,4})(?=\.\w+$)")


def _download(url: str) -> bytes:  # patched in tests via params["fetch"]
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 teardown-kit"}
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def pick_images(urls: list[str]) -> list[str]:
    """Collapse srcset variants (name-640.webp, name-1280.avif, ...) to the widest readable one per image."""
    groups: dict[str, list[str]] = {}
    for u in urls:
        p = urlparse(u).path.lower()
        if Path(p).suffix not in OK_EXT or "-blur." in p:
            continue
        groups.setdefault(HINT.sub("", u), []).append(u)
    return [
        max(g, key=lambda u: int((HINT.search(u) or [0, 0])[1]))
        for g in groups.values()
    ]


@register("capture", "screens", inp=Seed, out=Screen, version="1")
def capture(recs: list[Seed], params: dict) -> list[Screen]:
    """Seed -> Screens. Required: out_dir. Optional: bin (firecrawl), timeout (240), retries (6), min_width (600),
    fold_height (1080), slice_height (1200; 0 = no sections), fetch (callable(url) -> bytes, tests stub it)."""
    binary, timeout = params.get("bin", "firecrawl"), int(params.get("timeout", 240))
    min_w, fold, step = (
        int(params.get("min_width", 600)),
        int(params.get("fold_height", 1080)),
        int(params.get("slice_height", 1200)),
    )
    fetch = params.get("fetch") or _download
    out = Path(params["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    seen: set[str] = (
        set()
    )  # same file on several pages (logo strips, shared hero art) is kept once, on its first page
    screens: list[Screen] = []

    def keep(url, data, ext, variant, image_url=None) -> Screen | None:
        digest = sha(data)
        if digest in seen:
            return None
        seen.add(digest)
        dest = out / f"{digest[:16]}{ext}"
        dest.write_bytes(data)
        w, h = dims(dest) or (None, None)
        return Screen(
            id=digest[:12], url=url, file=str(dest), kind="web_page", variant=variant, sha256=digest,
            width=w, height=h, image_url=image_url,
        )  # fmt: skip

    for s in recs:
        gap = None
        with tempfile.TemporaryDirectory() as td:
            res = Path(td) / "r.json"
            try:
                r = _run(
                    [binary, "scrape", s.url, "--format", "images", "--full-page-screenshot", "--json", "-o", str(res)],
                    timeout, int(params.get("retries", 6)),
                )  # fmt: skip
                err = (r.stderr or r.stdout)[:300] if r.returncode else None
            except subprocess.TimeoutExpired:
                err = f"timeout after {timeout}s"
            doc = json.loads(res.read_text()) if not err and res.exists() else {}
            title = (doc.get("metadata") or {}).get("title") or ""
            png = None
            if doc.get("screenshot"):
                try:
                    png = fetch(doc["screenshot"])
                except Exception as e:  # noqa: BLE001 - any download failure is a gap, not a crash
                    err = f"screenshot download: {type(e).__name__}"
            if not png:
                gap = "blocked"
            elif SOFT_404.search("# " + title):
                gap = "absent"
            if gap:
                (out / f"{s.id}.block.txt").write_text(
                    f"url: {s.url}\ngap: {gap}\nerror: {err}\ntitle: {title}\n"
                )
                screens.append(
                    Screen(
                        id=s.id, url=s.url, file="", kind="web_page", sha256="", gap=gap
                    )
                )
                continue
            src = Path(td) / "full.png"
            src.write_bytes(png)
            wh = dims(src)
            h = wh[1] if wh else 0
            jobs = [("full", 0, h), ("fold", 0, min(fold, h))]
            jobs += [
                ("section", y, min(step, h - y))
                for y in (range(0, h, step) if step else [])
                if h - y >= step // 4
            ]
            for variant, y, ph in jobs:
                tmp = Path(td) / f"{variant}{y}.jpg"
                if (
                    ph > 0
                    and crop_jpg(src, tmp, y, ph)
                    and (sc := keep(s.url, tmp.read_bytes(), ".jpg", variant))
                ):
                    screens.append(sc)
            og = (doc.get("metadata") or {}).get("og:image")
            # og:image is a string on most pages and a list on some (a real page returned a list)
            urls = [urljoin(s.url, u) for u in doc.get("images", [])]
            urls += [
                urljoin(s.url, u)
                for u in ([og] if isinstance(og, str) else og or [])
                if isinstance(u, str)
            ]
            for u in pick_images(urls):
                try:
                    data = fetch(u)
                except Exception:  # noqa: BLE001, S112 - a dead image link is not a page gap
                    continue
                tmp = (
                    Path(td)
                    / f"img{len(screens)}{Path(urlparse(u).path).suffix.lower()}"
                )
                tmp.write_bytes(data)
                d = dims(tmp)
                if (
                    d
                    and d[0] >= min_w
                    and (sc := keep(s.url, data, tmp.suffix, "page_image", u))
                ):
                    screens.append(sc)
    return screens
