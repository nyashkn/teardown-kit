"""Offline: every collected comment (raw/*.jsonl and any `files` in sources.toml), deduplicated -> corpus.jsonl.
Run as the first step of `teardown-kit cross comments build`.
"""

import re
import tomllib
from collections import Counter

from .collect import read_jsonl, write_jsonl

STORES = ("google_play", "app_store")
MIRRORS = r"//(hn\.|alt-hn)|hackernews"  # copies of Hacker News threads; the thread itself is read
SOURCES = ("apps", "stored", "web", "youtube", "hn")


def informative(text):
    """Long enough to quote: at least 5 words, or 8 characters of Chinese or Japanese."""
    cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff]", text))
    return cjk >= 8 or len(re.findall(r"[^\W\d_]{2,}|\b[aIi]\b", text)) >= 5


def pool(here, cfg):
    """All comments, one per id and one per product+text. Store rows win over copies found elsewhere."""
    rows = [r for name in SOURCES for r in read_jsonl(here / "raw" / f"{name}.jsonl")]
    for p in cfg["product"]:
        for pattern in p.get("files", []):
            for f in sorted(here.glob(pattern)):
                for n, r in enumerate(read_jsonl(f)):
                    rows.append(
                        {
                            "source": "file",
                            "rating": None,
                            "date": None,
                            "url": str(f.name),
                        }
                        | r
                        | {
                            "product": p["key"],
                            "id": f"file:{r.get('id', f'{f.name}:{n}')}",
                        }
                    )
    vendor = {
        p["key"]: re.compile(p["vendor"], re.IGNORECASE)
        for p in cfg["product"]
        if p.get("vendor")
    }
    ids, texts, out = set(), set(), []
    for r in sorted(
        rows,
        key=lambda r: (
            r["product"],
            r.get("source") not in STORES,
            r.get("flag") is None,
            r["source"] or "",
            r["id"],
        ),
    ):
        r["text"] = (r.get("text") or "").strip()
        url = r.get("url") or ""
        # the same comment copied with a different ending still has the same opening
        key = (r["product"], re.sub(r"\W+", "", r["text"].lower())[:140])
        if (
            not r["text"]
            or re.search(MIRRORS, url)
            or (r["product"], r["id"]) in ids
            or (len(key[1]) > 30 and key in texts)
        ):
            continue
        social = re.search(r"(linkedin|facebook|instagram)\.com/(.*)", url)
        if (
            social
            and r["product"] in vendor
            and vendor[r["product"]].search(
                social[2].removeprefix("posts/").removeprefix("company/")
            )
        ):
            r["flag"] = "vendor_run"  # a post on the vendor's own page
        ids.add((r["product"], r["id"]))
        texts.add(key)
        if r.get("source") in STORES:
            r["channel"] = (
                f"{'Google Play' if r['source'] == 'google_play' else 'App Store'} review of the app {r.get('app') or ''}".strip()
            )
        out.append(r)
    return sorted(out, key=lambda r: (r["product"], r["id"]))


def main(here):
    rows = pool(here, tomllib.loads((here / "sources.toml").read_text()))
    write_jsonl(here / "corpus.jsonl", rows)
    store = Counter(r["product"] for r in rows if r["source"] in STORES)
    web = Counter(r["product"] for r in rows if r["source"] not in STORES)
    print(
        len(rows),
        "comments:",
        sum(store.values()),
        "from app stores,",
        sum(web.values()),
        "from elsewhere",
    )
    for k in sorted(store.keys() | web.keys()):
        print(f"  {k:16s} store {store[k]:6d} elsewhere {web[k]:6d}")
