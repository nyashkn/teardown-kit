"""Network step: app-store reviews into raw/apps.jsonl, and a snapshot of review rows the subjects already hold into raw/stored.jsonl.

  uv run --with google-play-scraper teardown-kit cross comments collect apps             # all products
  uv run --with google-play-scraper teardown-kit cross comments collect apps uworld      # only these (merged into what is there)

Free public endpoints, no accounts. Reviewer names are never stored. Google Play splits reviews by interface language,
not by country, and is read newest-first once per language and star rating (up to 200 each). Apple's RSS feed is read per
storefront, newest first, up to 10 pages of 50.
"""

import gzip
import json
import re
import time
import tomllib
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"


def read_jsonl(p):
    p = Path(p)
    if not p.exists():
        return []
    raw = gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes()
    # split on newlines only: splitlines() would also break on U+2028 inside a comment
    return [json.loads(x) for x in raw.decode().split("\n") if x.strip()]


# e-mail addresses and phone numbers that people typed into a comment are not stored
CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}(?:\.[A-Za-z]{2,})?|\+\d[\d -]{8,13}\d|(?<![\w/=.-])(?:0\d{9}|[6-9]\d{9})(?![\w/-])"
)


def mask(r):
    out = dict(r)
    for k in ("text", "quote"):
        if isinstance(out.get(k), str):
            out[k] = CONTACT.sub("[removed]", out[k])
    if isinstance(out.get("comments"), list):
        out["comments"] = [mask(c) for c in out["comments"]]
    return out


def write_jsonl(p, rows):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(
        "".join(json.dumps(mask(r), ensure_ascii=False) + "\n" for r in rows)
    )


def fetch_json(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30
            ) as r:
                return json.load(r)
        except (urllib.error.URLError, ValueError, TimeoutError) as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url}: {err}")


def itunes(product, app, cc, gaps):
    out = []
    for page in range(1, 11):
        url = f"https://itunes.apple.com/{cc}/rss/customerreviews/page={page}/id={app}/sortby=mostrecent/json"
        try:
            entries = fetch_json(url)["feed"].get("entry") or []
        except (RuntimeError, KeyError) as e:
            gaps.append(f"{product} app_store {app} {cc} page {page}: {e}")
            break
        entries = [entries] if isinstance(entries, dict) else entries
        for e in entries:
            if "im:rating" not in e:
                continue
            out.append(
                {
                    "id": f"as:{e['id']['label']}",
                    "product": product,
                    "source": "app_store",
                    "app": app,
                    "country": cc.upper(),
                    "date": e.get("updated", {}).get("label", "")[:10],
                    "rating": int(e["im:rating"]["label"]),
                    "title": e.get("title", {}).get("label"),
                    "text": e["content"]["label"],
                    "url": url,
                }
            )
        if len(entries) < 50:
            break
        time.sleep(0.3)
    return out


def play(product, app, lang, gaps):
    from google_play_scraper import Sort, reviews

    out = []
    for star in range(1, 6):
        try:
            batch, _ = reviews(
                app,
                lang=lang,
                country="ke" if lang in ("en", "sw") else "us",
                sort=Sort.NEWEST,
                count=200,
                filter_score_with=star,
            )
        except Exception as e:  # noqa: BLE001 - a refused pull is a recorded gap
            gaps.append(
                f"{product} google_play {app} {lang} {star}: {type(e).__name__}: {e}"
            )
            continue
        for r in batch:
            out.append(
                {
                    "id": f"gp:{r['reviewId']}",
                    "product": product,
                    "source": "google_play",
                    "app": app,
                    "lang": lang,
                    "date": r["at"].date().isoformat(),
                    "rating": r["score"],
                    "title": None,
                    "text": (r.get("content") or "").strip(),
                    "url": f"https://play.google.com/store/apps/details?id={app}&reviewId={r['reviewId']}",
                }
            )
    return out


def stored_row(product, r, youtube_thread=""):
    """A subject's stored review row (several shapes) -> our row; None for gap records and ratings without text.
    `youtube_thread` is the product's `stored_youtube_thread` in sources.toml: what the videos behind stored YouTube comments were about."""
    text = (r.get("text") or r.get("quote") or "").strip()
    if (
        r.get("gap") or not text or text.startswith(("source url:", "Title:"))
    ):  # fetch notes and page dumps, not comments
        return None
    src = {
        "play": "google_play",
        "ios": "app_store",
        "reclameaqui-copy": "reclame_aqui",
    }.get(r.get("source"), r.get("source"))
    rid = str(r.get("id") or "")
    prefix = {"google_play": "gp:", "app_store": "as:"}.get(src, f"{src}:")
    url = r.get("url") or r.get("thread") or (rid if rid.startswith("http") else "")
    if not url and src == "google_play" and r.get("app"):
        url = f"https://play.google.com/store/apps/details?id={r['app']}&reviewId={rid}"
    extra = {}
    if sub := re.search(r"reddit\.com/(r/\w+)", url):
        extra["channel"] = sub.group(1)
    if src == "youtube_comment":
        src, extra = (
            "youtube",
            {
                "channel": "youtube",
                "thread": youtube_thread,
                "flag": "vendor_run" if r.get("video_origin") == "vendor" else None,
            },
        )
    return extra | {
        "id": prefix + rid,
        "product": product,
        "source": src,
        "app": r.get("app"),
        "country": r.get("country"),
        "date": r.get("date") or r.get("date_text"),
        "rating": r.get("rating") if isinstance(r.get("rating"), int) else None,
        "lang": r.get("pulled_lang") or r.get("lang"),
        "title": r.get("title"),
        "text": text,
        "url": url,
    }


def main(here, only):
    """`here` is the portfolio's feedback folder; `stored` globs are relative to the teardowns folder two levels up."""
    teardowns = here.resolve().parent.parent
    cfg = tomllib.loads((here / "sources.toml").read_text())
    products = [p for p in cfg["product"] if not only or p["key"] in only]
    gaps, jobs, stored = [], [], []
    for p in products:
        k = p["key"]
        jobs += [
            (play, k, a, lang)
            for a in p.get("play", [])
            for lang in p.get("play_langs", ["en"])
        ]
        jobs += [
            (itunes, k, a, cc)
            for a in p.get("ios", [])
            for cc in p.get("storefronts", cfg["storefronts"]).split(",")
        ]
        for pattern in p.get("stored", []):
            for f in sorted(teardowns.glob(pattern)):
                for r in read_jsonl(f):
                    if row := stored_row(k, r, p.get("stored_youtube_thread", "")):
                        stored.append(
                            row | {"stored_in": str(f.relative_to(teardowns))}
                        )
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda j: j[0](j[1], j[2], j[3], gaps), jobs))
    keys = {p["key"] for p in products}
    for name, new in (
        ("apps", [r for rows in results for r in rows if r["text"]]),
        ("stored", stored),
    ):
        path = here / "raw" / f"{name}.jsonl"
        # app rows accumulate (Apple's feed drops entries from one call to the next); the stored snapshot is replaced
        kept = [
            r for r in read_jsonl(path) if name == "apps" or r["product"] not in keys
        ]
        merged = {(r["product"], r["id"]): r for r in kept + new}
        write_jsonl(
            path, sorted(merged.values(), key=lambda r: (r["product"], r["id"]))
        )
        print(name, len(merged), "rows")
    (here / "raw" / "gaps.txt").write_text("".join(g + "\n" for g in gaps))
    print(len(gaps), "gaps")
