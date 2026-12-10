"""Firecrawl CLI providers: discover (map) and harvest (scrape). Leaves: registers on import.

A scrape that exits 0 can still be a soft 404 (observed on a real site: 25 KB page, '# Page not found'),
so success is judged on the content, and every failure becomes a gap record plus a .block.txt (ADR 0005).
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from teardown_kit import usage
from teardown_kit.contracts import Seed, SourceDoc
from teardown_kit.registry import register
from teardown_kit.subject import seed_id

SOFT_404 = re.compile(r"^#+\s*(page not found|404\b)", re.IGNORECASE | re.MULTILINE)


_sleep = time.sleep  # patched in tests
RATE = re.compile(r"retry after (\d+)s", re.IGNORECASE)
LIMIT = re.compile(r"rate limit|too many requests|\b429\b", re.IGNORECASE)


def _run(
    args: list[str], timeout: int, retries: int = 6
) -> subprocess.CompletedProcess:
    """Run the CLI; on a rate limit wait the advertised retry-after, else back off with jitter and try again (the
    ~10 scrapes/min slot is shared by every run on the machine; see docs/friction-log.md)."""
    for attempt in range(retries + 1):
        t0 = time.monotonic()
        r = subprocess.run(
            args, check=False, capture_output=True, text=True, timeout=timeout
        )
        # credits are not reported by the CLI: calls by subcommand (scrape, map) are the unit
        usage.record(
            "firecrawl",
            args[1] if len(args) > 1 else "",
            failed=int(bool(r.returncode)),
            seconds=time.monotonic() - t0,
        )
        out = (r.stderr or "") + (r.stdout or "")
        if not r.returncode or not LIMIT.search(out) or attempt == retries:
            return r
        # the slot is shared with every other run on the machine: wait the advertised time, else back off with jitter
        m = RATE.search(out)
        _sleep(int(m.group(1)) + 1 if m else 10 * 2**attempt + random.uniform(0, 2))
    return r  # pragma: no cover


@register("discover", "firecrawl_map", inp=Seed, out=Seed, version="1")
def firecrawl_map(recs: list[Seed], params: dict) -> list[Seed]:
    """Seed site URL -> one Seed per discovered page on the same host (the seed itself included)."""
    binary, limit, timeout = (
        params.get("bin", "firecrawl"),
        str(params.get("limit", 500)),
        int(params.get("timeout", 180)),
    )
    out: dict[str, Seed] = {}
    for s in recs:
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "map.json"
            r = _run(
                [binary, "map", s.url, "--json", "--limit", limit, "-o", str(dest)],
                timeout,
            )
            if r.returncode or not dest.exists():
                raise RuntimeError(
                    f"map {s.url} failed: {(r.stderr or r.stdout)[:300]}"
                )
            links = json.loads(dest.read_text())["data"]["links"]
        host = urlparse(s.url).netloc
        for item in [{"url": s.url}, *links]:
            u = item["url"]
            if urlparse(u).netloc == host and u not in out:
                out[u] = Seed(
                    id=seed_id(u),
                    url=u,
                    segment=s.segment,
                    origin=s.origin,
                    title=item.get("title"),
                )
    return list(out.values())


@register("harvest", "firecrawl_scrape", inp=Seed, out=SourceDoc, version="1")
def firecrawl_scrape(recs: list[Seed], params: dict) -> list[SourceDoc]:
    """Seed -> SourceDoc. Required param: corpus_dir. Optional: bin, timeout, min_chars (default 500)."""
    binary, timeout, min_chars = (
        params.get("bin", "firecrawl"),
        int(params.get("timeout", 180)),
        int(params.get("min_chars", 500)),
    )
    corpus = Path(params["corpus_dir"])
    corpus.mkdir(parents=True, exist_ok=True)
    docs: list[SourceDoc] = []
    for s in recs:
        dest = corpus / f"{s.id}.md"
        dest.unlink(missing_ok=True)
        try:
            r = _run(
                [binary, "scrape", s.url, "-o", str(dest)],
                timeout,
                int(params.get("retries", 6)),
            )
            err = (r.stderr or r.stdout)[:500] if r.returncode else None
        except subprocess.TimeoutExpired:
            err = f"timeout after {timeout}s"
        body = dest.read_bytes() if dest.exists() else b""
        text = body.decode("utf-8", "replace")
        gap = None
        if err or not body:
            gap = "blocked"
        elif SOFT_404.search(text):
            gap = "absent"
        elif len(text.strip()) < min_chars:
            gap = "thin"
        if gap:
            (corpus / f"{s.id}.block.txt").write_text(
                f"url: {s.url}\ngap: {gap}\nbytes: {len(body)}\nerror: {err}\n---\n{text[:500]}"
            )
        docs.append(
            SourceDoc(
                id=s.id,
                url=s.url,
                file=str(dest) if body else "",
                sha256=hashlib.sha256(body).hexdigest(),
                origin=s.origin,
                segment=s.segment,
                gap=gap,
                fetched_at=datetime.now(UTC).isoformat(timespec="seconds"),
            )
        )
    return docs
