"""Network step: comments under YouTube videos and on Hacker News.

  uv run --with "yt-dlp[default]" --with bgutil-ytdlp-pot-provider teardown-kit cross comments collect video [product ...]
  (needs node and the PO-token server on 127.0.0.1:4416)

YouTube: each `youtube` query in sources.toml is searched; videos whose title names the product are read, up to 100 top
comments each. The uploader's own comments are dropped; no author names are kept. Comments under the vendor's own videos
are marked vendor_run. Videos already read are kept in raw/videos.jsonl and not read again.
Hacker News: comments that name the product (hn = "any") or sit under a story that does (hn = "story"), from the public
Algolia API. Output: raw/youtube.jsonl and raw/hn.jsonl; every attempt is logged in raw/coverage_video.jsonl.
"""

import html
import json
import re
import time
import tomllib
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from .collect import fetch_json, read_jsonl, write_jsonl

VIDEOS_PER_QUERY, VIDEOS_PER_PRODUCT = 10, 14


def ydl(**opts):
    from yt_dlp import YoutubeDL

    return YoutubeDL(
        {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "js_runtimes": {"node": {}},
            "socket_timeout": 30,
        }
        | opts
    )


def search(job):
    product, query = job
    try:
        with ydl(extract_flat=True) as y:
            found = y.extract_info(
                f"ytsearch{VIDEOS_PER_QUERY}:{query}", download=False
            )["entries"]
    except Exception as e:  # noqa: BLE001 - a refused search is a recorded gap
        return product, query, None, f"{type(e).__name__}: {e}"[:200]
    return (
        product,
        query,
        [{"id": v["id"], "title": v.get("title") or ""} for v in found],
        None,
    )


class Refusals:
    """yt-dlp carries on after YouTube refuses a call and returns no comments; keep what it said."""

    def __init__(self):
        self.seen = []

    def debug(self, msg):
        pass

    info = debug

    def warning(self, msg):
        if re.search(r"429|403|not a bot|Too Many Requests", msg):
            self.seen.append(msg[:200])

    error = warning


def read_video(job):
    product, vid = job
    time.sleep(6)  # YouTube answers 429 to a faster reader
    refused = Refusals()
    try:
        with ydl(
            getcomments=True,
            ignore_no_formats_error=True,
            logger=refused,
            no_warnings=False,
            extractor_args={
                "youtube": {
                    "max_comments": ["100", "100", "0", "0"],
                    "comment_sort": ["top"],
                }
            },
        ) as y:
            d = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    except Exception as e:  # noqa: BLE001
        return {
            "product": product,
            "video": vid,
            "status": "blocked",
            "error": f"{type(e).__name__}: {e}"[:200],
            "comments": [],
        }
    comments = [
        {
            "id": c["id"],
            "text": c["text"],
            "date": datetime.fromtimestamp(c["timestamp"], UTC).date().isoformat()
            if c.get("timestamp")
            else None,
        }
        for c in d.get("comments") or []
        if not c.get("author_is_uploader") and c.get("text")
    ]
    status = "ok" if comments else "blocked" if refused.seen else "no comments"
    return {
        "product": product,
        "video": vid,
        "status": status,
        "error": refused.seen[0] if refused.seen and not comments else None,
        "title": d.get("title"),
        "channel": d.get("channel") or "",
        "comments": comments,
    }


def hacker_news(p, match):
    mode, out = p["hn"], []
    q = urllib.parse.quote(
        f'"{p["name"].split(" (")[0].replace(" Feedback Studio", "")}"'
    )
    for page in range(2):
        data = fetch_json(
            f"https://hn.algolia.com/api/v1/search?query={q}&tags=comment&hitsPerPage=100&page={page}&advancedSyntax=true"
        )
        for h in data["hits"]:
            text = html.unescape(
                re.sub(
                    r"<[^>]+>", " ", (h.get("comment_text") or "").replace("<p>", "\n")
                )
            ).strip()
            title = h.get("story_title") or ""
            if match.search(title) or (mode == "any" and match.search(text)):
                out.append(
                    {
                        "id": f"hn:{h['objectID']}",
                        "product": p["key"],
                        "source": "hacker_news",
                        "channel": "news.ycombinator.com",
                        "thread": title,
                        "date": (h.get("created_at") or "")[:10],
                        "rating": None,
                        "text": text,
                        "url": f"https://news.ycombinator.com/item?id={h['objectID']}",
                    }
                )
        if page + 1 >= data["nbPages"]:
            break
    return out


def main(here, only):
    cfg = tomllib.loads((here / "sources.toml").read_text())
    products = [p for p in cfg["product"] if not only or p["key"] in only]
    match = {
        p["key"]: re.compile(p.get("match", p["key"]), re.IGNORECASE)
        for p in cfg["product"]
    }
    vendor = {
        p["key"]: re.compile(p["vendor"], re.IGNORECASE)
        for p in cfg["product"]
        if p.get("vendor")
    }
    cache_path, log_path = (
        here / "raw" / "videos.jsonl",
        here / "raw" / "coverage_video.jsonl",
    )
    cache = {(v["product"], v["video"]): v for v in read_jsonl(cache_path)}
    log = [
        x
        for x in read_jsonl(log_path)
        if x["product"] not in {p["key"] for p in products}
    ]

    with ydl():
        pass
    with ThreadPoolExecutor(4) as ex:
        searches = list(
            ex.map(
                search, [(p["key"], q) for p in products for q in p.get("youtube", [])]
            )
        )
    wanted = {p["key"]: [] for p in products}
    for product, query, videos, error in searches:
        named = [v["id"] for v in videos or [] if match[product].search(v["title"])]
        log.append(
            {
                "product": product,
                "site": "youtube",
                "query": query,
                "status": "blocked"
                if error
                else "ok"
                if named
                else "no video names the product",
                "error": error,
                "n": len(named),
            }
        )
        wanted[product].append(named)
    jobs = []
    for product, lists in wanted.items():  # take from each query in turn
        ids = []
        for i in range(max((len(x) for x in lists), default=0)):
            ids += [x[i] for x in lists if i < len(x) and x[i] not in ids]
        jobs += [
            (product, v)
            for v in ids[:VIDEOS_PER_PRODUCT]
            if cache.get((product, v), {}).get("status") not in ("ok", "no comments")
        ]
    with cache_path.open("a") as f:
        refusals = 0
        for v in map(read_video, jobs):
            cache[v["product"], v["video"]] = v
            f.write(json.dumps(v, ensure_ascii=False) + "\n")
            f.flush()
            refusals = refusals + 1 if v["status"] == "blocked" else 0
            if (
                refusals >= 8
            ):  # YouTube is refusing this address: stop, what is left stays a recorded gap
                break
    for product, vid in jobs:
        cache.setdefault(
            (product, vid),
            {
                "product": product,
                "video": vid,
                "status": "blocked",
                "error": "not read: YouTube refusing",
                "comments": [],
            },
        )
    write_jsonl(cache_path, cache.values())
    rows = {}
    for v in cache.values():
        flag = (
            "vendor_run"
            if v["product"] in vendor
            and vendor[v["product"]].search(v.get("channel") or "")
            else None
        )
        for c in v["comments"]:
            rows[v["product"], c["id"]] = {
                "id": f"yt:{c['id']}",
                "product": v["product"],
                "source": "youtube",
                "channel": "youtube",
                "thread": v["title"],
                "flag": flag,
                "date": c["date"],
                "rating": None,
                "text": c["text"].strip(),
                "url": f"https://www.youtube.com/watch?v={v['video']}&lc={c['id']}",
            }
    write_jsonl(
        here / "raw" / "youtube.jsonl",
        sorted(rows.values(), key=lambda r: (r["product"], r["id"])),
    )

    hn = [
        r
        for r in read_jsonl(here / "raw" / "hn.jsonl")
        if r["product"] not in {p["key"] for p in products}
    ]
    for p in products:
        if p.get("hn"):
            got = hacker_news(p, match[p["key"]])
            hn += got
            log.append(
                {
                    "product": p["key"],
                    "site": "hacker_news",
                    "status": "ok" if got else "no comment names it",
                    "n": len(got),
                }
            )
    write_jsonl(
        here / "raw" / "hn.jsonl",
        sorted(
            {(r["product"], r["id"]): r for r in hn}.values(),
            key=lambda r: (r["product"], r["id"]),
        ),
    )
    write_jsonl(log_path, log)
    from collections import Counter

    print("youtube", len(rows), dict(Counter(k for k, _ in rows)))
    print("hn", len(hn), dict(Counter(r["product"] for r in hn)))
    print("videos", dict(Counter(v["status"] for v in cache.values())))
