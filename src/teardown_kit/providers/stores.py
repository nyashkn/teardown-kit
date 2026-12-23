"""Public store evidence: reviews (Google Play, iTunes lookup/RSS), listing text and theme tags. Leaves: register on import.

Public pages and public endpoints only: no login, no install, nothing posted, nobody contacted. Reviewer names and
avatars are never stored (text, rating, date, version, helpful count and the developer's reply only). A store or
storefront that refuses (403/429/402/5xx, a refusal page, an empty parse) becomes a gap record, never an absence; every
request is paced by `pause`, so one store's rate limit does not become a block. Before any review pull the listing is
looked up: Google Play goes on serving reviews for a delisted package, so an app that is not listed (or whose lookup is
refused) yields one gap record and no reviews. A `google_play_scraper` import is deferred, so the other providers work
without the dependency.

Params are per function in its docstring; `fetch` (tests) and `scraper` (tests) replace the network and the library.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from teardown_kit.contracts import Gap, Review, Seed, SourceDoc
from teardown_kit.registry import register
from teardown_kit.reviews import rules, script_of, tag
from teardown_kit.subject import seed_id

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
LOOKUP = "https://itunes.apple.com/lookup?id={app}&country={cc}&entity=software"
RSS = (
    "https://itunes.apple.com/{cc}/rss/customerreviews/id={app}/sortby=mostrecent/json"
)
APPLE_ID = re.compile(r"/id(\d+)")
PLAY_ID = re.compile(r"[?&]id=([\w.]+)")
PLAY_URL = "https://play.google.com/store/apps/details?id={app}"
GAP_BASIS = "storefront queried; the reviewer's own country is not exposed"

_sleep = time.sleep  # patched in tests


def _get(url: str, timeout: int) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def app_of(url: str, fallback: str | None = None) -> tuple[str, str]:
    """(store, app id) from a listing URL: an App Store url carries /id<digits>, a Play url ?id=<package>."""
    if "apps.apple.com" in url:
        m = APPLE_ID.search(url)
        return "app_store", m.group(1) if m else (fallback or "")
    if "play.google.com" in url:
        m = PLAY_ID.search(url)
        return "google_play", m.group(1) if m else (fallback or "")
    return "", fallback or ""


def _gap(store: str, app: str, url: str, why: str, gap: Gap = "blocked") -> Review:
    return Review(
        id=f"{app}:{hashlib.sha1(url.encode()).hexdigest()[:8]}:gap",
        source="google_play" if store == "google_play" else "app_store",
        app=app,
        url=url,
        country_basis=GAP_BASIS,
        text=f"gap: {why}"[:500],
        gap=gap,
    )


def _unlisted(
    store: str, app: str, ccs: list[str], fetch, timeout: int, pause: float
) -> Review | None:
    """The gap record that replaces a review pull when the listing cannot be found; None when it is live. Play: the
    public page in the first storefront (404 = delisted). App Store: the lookup API, storefront by storefront until
    one lists the app."""
    if store == "google_play":
        url = f"{PLAY_URL.format(app=app)}&gl={ccs[0].upper()}"
        status, _ = fetch(url, timeout)
        if status == 200:
            return None
        if status == 404:
            why = "listing not found (HTTP 404): delisted or wrong package"
            return _gap(store, app, url, why, "absent")
        why = f"listing lookup HTTP {status}; reviews not pulled"
        return _gap(store, app, url, why)
    refused, url = [], ""
    for i, cc in enumerate(ccs):
        if i and pause:
            _sleep(pause)
        url = LOOKUP.format(app=app, cc=cc.strip())
        status, body = fetch(url, timeout)
        try:
            results = json.loads(body).get("results") if status == 200 else None
        except ValueError:
            results = None
        if results:
            return None
        if results is None:
            refused.append(f"{cc}: HTTP {status}")
    if refused:
        why = f"listing lookup refused ({', '.join(refused)}); reviews not pulled"
        return _gap(store, app, url, why)
    why = f"not listed in {', '.join(ccs)}: delisted or wrong id"
    return _gap(store, app, url, why, "absent")


# ---------------------------------------------------------------- iTunes (App Store): lookup + RSS, stdlib only
def _entry(e: dict, app: str, cc: str) -> Review | None:
    """One RSS entry -> Review. Author names, avatars and links are dropped at the door."""
    try:
        text = e["content"]["label"]
        return Review(
            id=e["id"]["label"],
            source="app_store",
            app=app,
            date=(e.get("updated", {}).get("label") or "")[:10],
            rating=int(e["im:rating"]["label"]),
            title=e.get("title", {}).get("label"),
            text=text,
            script=script_of(text),
            country=cc.upper(),
            country_basis=GAP_BASIS,
            app_version=e.get("im:version", {}).get("label"),
            url=RSS.format(cc=cc, app=app),
        )
    except (KeyError, TypeError, ValueError):
        return None


@register("reviews", "itunes", inp=Seed, out=Review, version="2")
def itunes_reviews(recs: list[Seed], params: dict) -> list[Review]:
    """App Store reviews from the public RSS feeds, one per storefront. Params: storefronts (comma list, default
    us,gb,ke,ng,gh,in,za,ca,au), timeout (30), pause (0.5 s), fetch (tests). A refused storefront is a gap record.
    A storefront with a rating but no written review yields nothing: that is a rating without text, not a gap."""
    ccs = str(params.get("storefronts", "us,gb,ke,ng,gh,in,za,ca,au")).split(",")
    timeout, pause = int(params.get("timeout", 30)), float(params.get("pause", 0.5))
    fetch = params.get("fetch") or _get
    out: list[Review] = []
    for s in recs:
        store, app = app_of(s.url, params.get("app"))
        if store != "app_store" or not app:
            continue
        if gone := _unlisted(store, app, ccs, fetch, timeout, pause):
            out.append(gone)
            continue
        for i, cc in enumerate(ccs):
            if i and pause:
                _sleep(pause)
            url = RSS.format(cc=cc.strip(), app=app)
            status, body = fetch(url, timeout)
            if status != 200:
                out.append(_gap("app_store", app, url, f"HTTP {status}"))
                continue
            try:
                feed = json.loads(body).get("feed", {})
            except ValueError:
                out.append(_gap("app_store", app, url, "not JSON"))
                continue
            entries = feed.get("entry") or []
            entries = [entries] if isinstance(entries, dict) else entries
            for e in entries:
                if r := _entry(e, app, cc.strip()):
                    out.append(r)
    return out


@register("listings", "itunes", inp=Seed, out=SourceDoc, version="1")
def itunes_listing(recs: list[Seed], params: dict) -> list[SourceDoc]:
    """App Store listing text from the public lookup API, one markdown view per storefront. Params: storefronts
    (default us,ke,ng,gh,in,gb), corpus_dir (required), timeout (30), pause (0.5 s), fetch (tests). A refused
    storefront is a gap SourceDoc."""
    ccs = str(params.get("storefronts", "us,ke,ng,gh,in,gb")).split(",")
    corpus = Path(params["corpus_dir"])
    corpus.mkdir(parents=True, exist_ok=True)
    timeout, pause = int(params.get("timeout", 30)), float(params.get("pause", 0.5))
    fetch = params.get("fetch") or _get
    docs: list[SourceDoc] = []
    for s in recs:
        store, app = app_of(s.url, params.get("app"))
        if store != "app_store" or not app:
            continue
        for i, cc in enumerate(ccs):
            if i and pause:
                _sleep(pause)
            url = LOOKUP.format(app=app, cc=cc.strip())
            status, body = fetch(url, timeout)
            gap = None
            text = ""
            if status != 200:
                gap = "blocked"
            else:
                try:
                    res = json.loads(body).get("results") or []
                except ValueError:
                    res, gap = [], "blocked"
                if res:
                    r = res[0]
                    text = (
                        f"# App Store listing ({cc.strip().upper()}): {r.get('trackName')}\n\n"
                        f"source url: {s.url}\nfetched: {_now()} through the public iTunes lookup API\n\n"
                        f"Seller: {r.get('sellerName')}\nBundle: {r.get('bundleId')}\nPrice: {r.get('formattedPrice')}\n"
                        f"Rating: {r.get('averageUserRating')} from {r.get('userRatingCount')} ratings\n"
                        f"Released: {r.get('releaseDate')}\nCurrent version: {r.get('version')} "
                        f"({r.get('currentVersionReleaseDate')})\n\n## What's New\n{r.get('releaseNotes') or ''}\n\n"
                        f"## Description\n{html.unescape(r.get('description') or '')}\n"
                    )
                elif gap is None:
                    gap = "absent"  # the app is not listed in this storefront
            body_b = text.encode() if text else b""
            dest = corpus / f"{seed_id(url)}.md"
            if body_b:
                dest.write_bytes(body_b)
            if gap:
                (corpus / f"{seed_id(url)}.block.txt").write_text(
                    f"url: {url}\ngap: {gap}\nstatus: {status}\n"
                )
            docs.append(
                SourceDoc(
                    id=seed_id(url),
                    url=url,
                    file=str(dest) if body_b else "",
                    sha256=hashlib.sha256(body_b).hexdigest(),
                    origin="third_party",
                    gap=gap,
                    fetched_at=_now(),
                )
            )
    return docs


# ---------------------------------------------------------------- Google Play (public review endpoint behind the page)
def _play_row(r: dict, app: str, lang: str, cc: str) -> Review:
    text = (r.get("content") or "").strip()
    return Review(
        id=r["reviewId"],
        source="google_play",
        app=app,
        date=r["at"].date().isoformat()
        if hasattr(r.get("at"), "date")
        else str(r.get("at") or "")[:10],
        rating=r.get("score"),
        text=text,
        script=script_of(text),
        country=cc.upper(),
        country_basis=GAP_BASIS,
        pulled_lang=lang,
        app_version=r.get("appVersion") or r.get("reviewCreatedVersion"),
        thumbs_up=r.get("thumbsUpCount"),
        dev_reply=r.get("replyContent"),
        dev_reply_date=r["repliedAt"].date().isoformat()
        if hasattr(r.get("repliedAt"), "date")
        else None,
        url=f"{PLAY_URL.format(app=app)}&reviewId={r['reviewId']}",
    )


@register("reviews", "play", inp=Seed, out=Review, version="2")
def play_reviews(recs: list[Seed], params: dict) -> list[Review]:
    """Google Play reviews, swept over the interface languages the listing serves (Play filters by language, so a
    single-language pull misses reviews). Params: langs (default en,hi), country (us), pages (3), count (100),
    timeout (30, the listing lookup), pause (0.5 s), fetch (tests, the listing lookup), scraper (tests: an object with
    `reviews(...)` and Sort-like constants), review_sort ('newest'). A delisted package is one gap record; a failed pull
    is a gap record per (app, language), never an empty result."""
    scraper = params.get("scraper")
    if scraper is None:
        try:
            from google_play_scraper import Sort
            from google_play_scraper import reviews as play_reviews_fn
        except ImportError:  # pragma: no cover - the dependency is optional
            raise RuntimeError(
                "google-play-scraper not installed: run under `uv run --with google-play-scraper`"
            ) from None
        scraper = type(
            "S", (), {"reviews": staticmethod(play_reviews_fn), "Sort": Sort}
        )()
    sort = getattr(
        getattr(scraper, "Sort", None),
        str(params.get("review_sort", "NEWEST")).upper(),
        None,
    )
    langs = str(params.get("langs", "en,hi")).split(",")
    cc = str(params.get("country", "us"))
    pages, count = int(params.get("pages", 3)), int(params.get("count", 100))
    pause = float(params.get("pause", 0.5))
    timeout, fetch = int(params.get("timeout", 30)), params.get("fetch") or _get
    out: list[Review] = []
    for s in recs:
        store, app = app_of(s.url, params.get("app"))
        if store != "google_play" or not app:
            continue
        if gone := _unlisted(store, app, [cc], fetch, timeout, pause):
            out.append(gone)
            continue
        for lang in (x.strip() for x in langs):
            seen: dict[str, Review] = {}
            tok, why = None, ""
            for page in range(pages):
                if page and pause:
                    _sleep(pause)
                kw = {"sort": sort} if sort is not None else {}
                try:
                    batch, tok = scraper.reviews(
                        app,
                        lang=lang,
                        country=cc,
                        count=count,
                        continuation_token=tok,
                        **kw,
                    )
                except Exception as e:  # noqa: BLE001 - a refused pull is a gap, not a crash
                    why = f"{type(e).__name__}: {e}"
                    break
                for r in batch:
                    seen.setdefault(r["reviewId"], _play_row(r, app, lang, cc))
                if not tok or not batch:
                    break
            if why and not seen:
                out.append(
                    _gap(
                        "google_play", app, f"{PLAY_URL.format(app=app)}&hl={lang}", why
                    )
                )
            out += seen.values()
    return out


@register("listings", "play", inp=Seed, out=SourceDoc, version="1")
def play_listing(recs: list[Seed], params: dict) -> list[SourceDoc]:
    """Google Play listing facts (installs, version, update date, permissions via the library's page data), one
    markdown view per (language, storefront). Params: storefronts ('en-us,en-in,hi-in'), corpus_dir (required),
    pause (0.5 s), scraper (tests). A refused storefront is a gap SourceDoc."""
    scraper = params.get("scraper")
    if scraper is None:
        try:
            from google_play_scraper import app as play_app
        except ImportError:  # pragma: no cover
            raise RuntimeError(
                "google-play-scraper not installed: run under `uv run --with google-play-scraper`"
            ) from None
        scraper = type("S", (), {"app": staticmethod(play_app)})()
    corpus = Path(params["corpus_dir"])
    corpus.mkdir(parents=True, exist_ok=True)
    pairs = [
        tuple(x.split("-", 1))
        for x in str(params.get("storefronts", "en-us,en-in,hi-in")).split(",")
    ]
    pause = float(params.get("pause", 0.5))
    docs: list[SourceDoc] = []
    for s in recs:
        store, app = app_of(s.url, params.get("app"))
        if store != "google_play" or not app:
            continue
        for i, (lang, cc) in enumerate(pairs):
            if i and pause:
                _sleep(pause)
            url = f"{PLAY_URL.format(app=app)}&hl={lang}&gl={cc.upper()}"
            gap, text, err = None, "", ""
            try:
                d = scraper.app(app, lang=lang, country=cc)
                text = (
                    f"# Google Play listing ({lang}/{cc.upper()}): {d.get('title')}\n\n"
                    f"source url: {url}\nfetched: {_now()} through the public page data (google-play-scraper)\n\n"
                    f"Installs: {d.get('installs')} (real installs: {d.get('realInstalls')})\n"
                    f"Rating: {d.get('score')} from {d.get('ratings')} ratings, {d.get('reviews')} reviews\n"
                    f"Version: {d.get('version')} (updated {d.get('lastUpdatedOn') or d.get('updated')})\n"
                    f"Content rating: {d.get('contentRating')}\nReleased: {d.get('released')}\n"
                    f"Price: {d.get('price')} {d.get('currency') or ''}\n\n"
                    f"## Summary\n{d.get('summary') or ''}\n\n## Description\n{d.get('description') or ''}\n\n"
                    f"## Recent changes\n{d.get('recentChanges') or ''}\n"
                )
            except Exception as e:  # noqa: BLE001
                gap = "blocked"
                text = ""
                err = f"{type(e).__name__}: {e}"
            body_b = text.encode() if text else b""
            dest = corpus / f"{seed_id(url)}.md"
            if body_b:
                dest.write_bytes(body_b)
            if gap:
                (corpus / f"{seed_id(url)}.block.txt").write_text(
                    f"url: {url}\ngap: {gap}\nerror: {err}\n"
                )
            docs.append(
                SourceDoc(
                    id=seed_id(url),
                    url=url,
                    file=str(dest) if body_b else "",
                    sha256=hashlib.sha256(body_b).hexdigest(),
                    origin="third_party",
                    gap=gap,
                    fetched_at=_now(),
                )
            )
    return docs


# ---------------------------------------------------------------- theme tags
@register("themes", "keywords", inp=Review, out=Review, version="1")
def keywords(recs: list[Review], params: dict) -> list[Review]:
    """Review -> Review with `themes` from a subject's YAML rules file. Required: rules. Themes are OUR READ
    (keyword hits over the text), so a reviews page says so and reports the count as keyword hits, not a classification."""
    return tag(recs, rules(params["rules"]))
