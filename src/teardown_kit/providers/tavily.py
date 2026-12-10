"""Tavily providers: discover (search) and harvest (extract) through the `tvly` CLI. Leaves: register on import.

The third-party route when Firecrawl's shared slot is the bottleneck (all four subject runs logged it). `tvly` reads
TAVILY_API_KEY from the environment (or its own login); no key is printed or put in an error. A refusal — Reddit answers
403 to both Firecrawl and Tavily — or an empty extraction becomes a gap SourceDoc, never an absence (ADR 0005).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from teardown_kit import usage
from teardown_kit.contracts import Seed, SourceDoc
from teardown_kit.registry import register
from teardown_kit.subject import seed_id

_sleep = time.sleep  # patched in tests
RATE = re.compile(r"rate limit|too many requests|429", re.IGNORECASE)


def _run(
    args: list[str], timeout: int, retries: int = 4
) -> subprocess.CompletedProcess:
    """Run tvly; back off on a rate-limit answer (the free/CLI cap is shared with every other run on the machine)."""
    for attempt in range(retries + 1):
        t0 = time.monotonic()
        r = subprocess.run(
            args, check=False, capture_output=True, text=True, timeout=timeout
        )
        usage.record(
            "tavily",
            args[2] if len(args) > 2 else "",
            failed=int(bool(r.returncode)),
            seconds=time.monotonic() - t0,
        )
        if (
            not r.returncode
            or attempt == retries
            or not RATE.search(r.stderr + r.stdout)
        ):
            return r
        _sleep(5 * 2**attempt)
    return r  # pragma: no cover


def _hits(stdout: str) -> list[dict]:
    try:
        return json.loads(stdout).get("results") or []
    except ValueError:
        return []


@register("discover", "tavily", inp=Seed, out=Seed, version="1")
def tavily_search(recs: list[Seed], params: dict) -> list[Seed]:
    """Seed -> one Seed per hit. Params: queries (list or 'a|b', required), limit (8), bin (tvly), timeout (120),
    retries (4), match / exclude (regex on title+content, as in youtube_search), origin (third_party)."""
    queries = params["queries"]
    queries = queries.split("|") if isinstance(queries, str) else list(queries)
    limit, binary = int(params.get("limit", 8)), params.get("bin", "tvly")
    rx = {
        k: re.compile(params[k], re.IGNORECASE) if params.get(k) else None
        for k in ("match", "exclude")
    }
    origin = params.get("origin", "third_party")
    segment = recs[0].segment if recs else None
    out: dict[str, Seed] = {}
    for q in queries:
        r = _run(
            [binary, "--json", "search", q, "--max-results", str(limit)],
            int(params.get("timeout", 120)),
            int(params.get("retries", 4)),
        )
        if r.returncode:
            raise RuntimeError(
                f"tvly search {q!r} failed: {(r.stderr or r.stdout)[:300]}"
            )
        for h in _hits(r.stdout):
            url = h.get("url")
            if not url:
                continue
            hay = f"{h.get('title') or ''} {h.get('content') or ''}"
            if (rx["match"] and not rx["match"].search(hay)) or (
                rx["exclude"] and rx["exclude"].search(hay)
            ):
                continue
            out.setdefault(
                url,
                Seed(
                    id=seed_id(url),
                    url=url,
                    segment=segment,
                    origin=origin,
                    title=h.get("title"),
                ),
            )
    return list(out.values())


def _content(data: dict, url: str) -> tuple[str, str]:
    """(text, why) from an extract response: the result for this url, else its failure reason."""
    for f in data.get("failed_results") or []:
        if f.get("url") == url:
            return "", str(f.get("error") or f.get("status") or "failed")[:300]
    for r in data.get("results") or []:
        if r.get("url") in (url, None):
            for k in ("raw_content", "content", "text"):
                if r.get(k):
                    return r[k], ""
            return (
                "",
                "",
            )  # the response named this url and carried no text: an absence, not a refusal
    return "", "no content in the response"


@register("harvest", "tavily", inp=Seed, out=SourceDoc, version="1")
def tavily_extract(recs: list[Seed], params: dict) -> list[SourceDoc]:
    """Seed -> SourceDoc, one markdown view per page. Required: corpus_dir. Params: bin (tvly), timeout (120),
    retries (4), min_chars (200). A refusal or an empty extraction is a gap record with its reason."""
    corpus = Path(params["corpus_dir"])
    corpus.mkdir(parents=True, exist_ok=True)
    timeout, min_chars = (
        int(params.get("timeout", 120)),
        int(params.get("min_chars", 200)),
    )
    binary = params.get("bin", "tvly")
    docs: list[SourceDoc] = []
    for s in recs:
        r = _run(
            [binary, "--json", "extract", s.url, "--format", "markdown"],
            timeout,
            int(params.get("retries", 4)),
        )
        why, text = "", ""
        if r.returncode:
            why = (r.stderr or r.stdout)[:300]
        else:
            try:
                text, why = _content(json.loads(r.stdout), s.url)
            except ValueError:
                why = "not JSON"
        body = (
            (
                f"# {s.title or s.url}\n\nsource url: {s.url}\n"
                f"fetched: {datetime.now(UTC).isoformat(timespec='seconds')} through tavily extract\n\n{text}\n"
            ).encode()
            if text
            else b""
        )
        gap = None
        if why:
            gap = "blocked"
        elif not text.strip():
            gap = "absent"
        elif len(text.strip()) < min_chars:
            gap = "thin"
        dest = corpus / f"{s.id}.md"
        if body:
            dest.write_bytes(body)
        if gap:
            (corpus / f"{s.id}.block.txt").write_text(
                f"url: {s.url}\ngap: {gap}\nbytes: {len(body)}\nerror: {why}\n---\n{text[:500]}"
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
