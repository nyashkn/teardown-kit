"""YouTube providers: discover (search) and harvest (transcript). Leaves: registers on import.

Search/metadata use the YouTube Data API v3 when a key is in the environment (YT_DATA_API_KEY, else YOUTUBE_API_KEY; run under
`infisical-mdundo`), else fall back to yt-dlp (run it as bin="uvx yt-dlp --js-runtimes node" when not installed). Captions always
come from yt-dlp: the Data API only downloads captions for videos you own. No captions is a gap (absent), a failed call is a gap
(blocked), never silently dropped (ADR 0005). The key goes in a header and is never logged or put in an error message.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shlex
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from teardown_kit.contracts import Seed, SourceDoc
from teardown_kit.registry import register
from teardown_kit.subject import seed_id

WATCH = "https://www.youtube.com/watch?v="
API = "https://www.googleapis.com/youtube/v3/"
_TAG = re.compile(r"<[^>]+>")
_CHANNEL = re.compile(r"UC[\w-]{22}")
_HANDLE = re.compile(r"@([\w.-]+)")


def _bin(params: dict) -> list[str]:
    return shlex.split(params.get("bin", "yt-dlp"))


def _list(v) -> list[str]:
    return [x.strip() for x in (v.split("|") if isinstance(v, str) else v) if x.strip()]


def _key(params: dict) -> str | None:
    if params.get("api") == "off":
        return None
    return os.environ.get(params.get("key_env", "YT_DATA_API_KEY")) or os.environ.get(
        "YOUTUBE_API_KEY"
    )


def _api(
    path: str, query: dict, key: str, timeout: int = 30
) -> dict:  # patched in tests
    req = Request(f"{API}{path}?{urlencode(query)}", headers={"X-Goog-Api-Key": key})
    try:
        with urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except (
        HTTPError
    ) as e:  # not re-raised with the URL/headers: keeps the key out of logs
        raise RuntimeError(
            f"youtube api {path}: HTTP {e.code} {e.read()[:200]!r}"
        ) from None


def _api_videos(ids: list[str], key: str) -> dict[str, dict]:
    """videos.list (1 quota unit per call, 50 ids) -> {id: {title, description, channel, channel_id, date, views}}."""
    out: dict[str, dict] = {}
    for i in range(0, len(ids), 50):
        r = _api(
            "videos",
            {"part": "snippet,statistics", "id": ",".join(ids[i : i + 50])},
            key,
        )
        for it in r.get("items", []):
            sn, st = it["snippet"], it.get("statistics", {})
            out[it["id"]] = {
                "id": it["id"],
                "title": sn.get("title"),
                "description": sn.get("description"),
                "channel": sn.get("channelTitle"),
                "channel_id": sn.get("channelId"),
                "date": (sn.get("publishedAt") or "")[:10],
                "views": st.get("viewCount"),
            }
    return out


def _hits_api(q: str, limit: int, key: str) -> list[dict]:
    """search.list (100 quota units; free tier is 10k/day). A channel URL, @handle or UC id lists that channel's uploads."""
    query = {"part": "snippet", "type": "video", "maxResults": min(limit, 50)}
    if q.startswith(("http", "channel:")) and (m := _CHANNEL.search(q)):
        query |= {"channelId": m.group(0), "order": "date"}
    elif q.startswith("http") and (m := _HANDLE.search(q)):
        r = _api("channels", {"part": "id", "forHandle": m.group(1)}, key)
        query |= {"channelId": r["items"][0]["id"], "order": "date"}
    else:
        query["q"] = q
    ids = [it["id"]["videoId"] for it in _api("search", query, key).get("items", [])]
    full = _api_videos(ids, key)
    return [full[i] for i in ids if i in full]


def _hits_ytdlp(q: str, limit: int, params: dict) -> list[dict]:
    target = (
        [q, "--playlist-end", str(limit)]
        if q.startswith("http")
        else [f"ytsearch{limit}:{q}"]
    )
    r = subprocess.run(
        [*_bin(params), *target, "--flat-playlist", "--dump-json"],
        check=False, capture_output=True, text=True, timeout=int(params.get("timeout", 120)),
    )  # fmt: skip
    if r.returncode:
        raise RuntimeError(f"search {q!r} failed: {(r.stderr or r.stdout)[:300]}")
    out = []
    for line in r.stdout.splitlines():
        if line.strip().startswith("{"):
            v = json.loads(line)
            out.append(
                {
                    "id": v["id"],
                    "title": v.get("title"),
                    "description": v.get("description"),
                    "channel": " ".join(
                        str(v.get(k) or "") for k in ("channel", "uploader_id")
                    ),
                    "channel_id": v.get("channel_id"),
                    "views": v.get("view_count"),
                }
            )
    return out


def vtt_to_text(vtt: str) -> str:
    """Strip WEBVTT header, cue timing and inline tags; collapse the rolling duplicates of auto-captions."""
    lines: list[str] = []
    for ln in vtt.splitlines():
        ln = html.unescape(_TAG.sub("", ln)).strip()
        if (
            not ln
            or "-->" in ln
            or ln.startswith(("WEBVTT", "Kind:", "Language:", "NOTE"))
        ):
            continue
        if not lines or lines[-1] != ln:
            lines.append(ln)
    return " ".join(lines)


@register("discover", "youtube_search", inp=Seed, out=Seed, version="2")
def youtube_search(recs: list[Seed], params: dict) -> list[Seed]:
    """Seed -> one Seed per YouTube video found. Params: queries (list or 'a|b'; a channel URL/@handle lists its uploads),
    match (regex title+description+channel must hit; default keep all), exclude (regex of namesakes, same text),
    limit (per query, 8), vendor_channel (regex on channel name/id -> origin vendor, else third_party),
    dropped_file (optional JSONL of rejected hits with reason), api ('off' forces yt-dlp), key_env, bin, timeout."""
    queries, limit = _list(params["queries"]), int(params.get("limit", 8))
    rx = {
        k: re.compile(params[k], re.IGNORECASE) if params.get(k) else None
        for k in ("match", "exclude", "vendor_channel")
    }
    key = _key(params)
    seg = recs[0].segment if recs else None
    kept: dict[str, Seed] = {}
    dropped: dict[str, dict] = {}
    for q in queries:
        for v in _hits_api(q, limit, key) if key else _hits_ytdlp(q, limit, params):
            vid = v["id"]
            if vid in kept or vid in dropped:
                continue
            hay = " ".join(
                str(v.get(k) or "") for k in ("title", "description", "channel")
            )
            why = (
                f"title/description/channel do not match /{params['match']}/"
                if rx["match"] and not rx["match"].search(hay)
                else f"namesake: matches exclude /{params['exclude']}/"
                if rx["exclude"] and rx["exclude"].search(hay)
                else None
            )
            if why:
                dropped[vid] = {
                    "id": vid,
                    "title": v["title"],
                    "channel": v["channel"],
                    "query": q,
                    "reason": why,
                }
                continue
            who = f"{v.get('channel')} {v.get('channel_id')}"
            kept[vid] = Seed(
                id=seed_id(WATCH + vid),
                url=WATCH + vid,
                segment=seg,
                title=v["title"],
                origin="vendor" if rx["vendor_channel"] and rx["vendor_channel"].search(who) else "third_party",
            )  # fmt: skip
    if params.get("dropped_file"):
        p = Path(params["dropped_file"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(d) + "\n" for d in dropped.values()))
    return list(kept.values())


@register("harvest", "youtube_transcript", inp=Seed, out=SourceDoc, version="2")
def youtube_transcript(recs: list[Seed], params: dict) -> list[SourceDoc]:
    """Seed -> SourceDoc; writes <corpus_dir>/<id>.md (title, channel, date, views, url + transcript).
    Required param: corpus_dir. Optional: bin, timeout, min_chars (default 200), lang (default en), retries (1), api, key_env."""
    timeout, min_chars, lang = (
        int(params.get("timeout", 180)),
        int(params.get("min_chars", 200)),
        params.get("lang", "en"),
    )
    corpus = Path(params["corpus_dir"])
    corpus.mkdir(parents=True, exist_ok=True)
    recs = list({s.id: s for s in recs}.values())  # seed shards may overlap
    key = _key(params)
    meta = _api_videos([s.url.rsplit("=", 1)[1] for s in recs], key) if key else {}
    docs: list[SourceDoc] = []
    for s in recs:
        dest = corpus / f"{s.id}.md"
        dest.unlink(missing_ok=True)
        info: dict = {}
        text, err = "", None
        with tempfile.TemporaryDirectory() as td:
            for _ in range(
                int(params.get("retries", 1)) + 1
            ):  # caption fetches fail transiently (seen 2026-11-30)
                try:
                    r = subprocess.run(
                        [
                            *_bin(params), "--skip-download", "--write-subs", "--write-auto-subs",
                            "--sub-langs", f"{lang}.*,{lang}", "--convert-subs", "vtt",
                            "--write-info-json", "-o", f"{td}/v.%(ext)s", s.url,
                        ],
                        check=False, capture_output=True, text=True, timeout=timeout,
                    )  # fmt: skip
                    err = (r.stderr or r.stdout)[:500] if r.returncode else None
                except subprocess.TimeoutExpired:
                    err = f"timeout after {timeout}s"
                if (ij := Path(td) / "v.info.json").exists():
                    info = json.loads(ij.read_text())
                # prefer human subs over auto-captions: auto ones carry a language suffix like en-orig
                vtts = sorted(
                    Path(td).glob("v.*.vtt"), key=lambda p: (p.name.count("-"), p.name)
                )
                if vtts:
                    text = vtt_to_text(vtts[0].read_text(errors="replace"))
                if text or not err:
                    break
        m = meta.get(s.url.rsplit("=", 1)[1], {})
        d = info.get("upload_date") or ""
        date = m.get("date") or f"{d[:4]}-{d[4:6]}-{d[6:]}"
        gap = None
        if not text:
            gap = (
                "blocked" if err else "absent"
            )  # a clean exit with no captions is absence; a failed call is not
        elif len(text) < min_chars:
            gap = "thin"
        head = (
            f"# {m.get('title') or info.get('title') or s.title or s.url}\n\n"
            f"- channel: {m.get('channel') or info.get('channel')}\n- date: {date}\n"
            f"- views: {m.get('views') or info.get('view_count')}\n- url: {s.url}\n"
        )
        body = (head + f"\n## Transcript\n\n{text}\n").encode() if text else b""
        if body:
            dest.write_bytes(body)
        if gap:
            desc = (m.get("description") or info.get("description") or "")[:500]
            (corpus / f"{s.id}.block.txt").write_text(
                f"url: {s.url}\ngap: {gap}\nbytes: {len(body)}\nerror: {err}\n---\n{head}\n{desc}"
            )
        docs.append(
            SourceDoc(
                id=s.id, url=s.url, file=str(dest) if body else "", sha256=hashlib.sha256(body).hexdigest(),
                origin=s.origin, segment=s.segment, gap=gap,
                fetched_at=datetime.now(UTC).isoformat(timespec="seconds"),
            )
        )  # fmt: skip
    return docs
