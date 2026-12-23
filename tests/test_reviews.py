import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from teardown_kit import reviews, runner
from teardown_kit.contracts import Review, SourceDoc
from teardown_kit.providers import stores  # noqa: F401 - registers the providers

RSS_ENTRY = {
    "id": {"label": "r1"},
    "author": {"name": {"label": "A Reviewer"}, "uri": {"label": "https://x"}},
    "updated": {"label": "2026-11-02T10:00:00-07:00"},
    "im:rating": {"label": "4"},
    "im:version": {"label": "2.1.3"},
    "title": {"label": "Useful"},
    "content": {"label": "The scan works but the upload is slow."},
    "link": {"attributes": {"href": "https://apps.apple.com/review"}},
}


def seed(tmp_path, url, name="in"):
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    from teardown_kit.contracts import Seed

    (d / "s.jsonl").write_text(
        Seed(id="s1", url=url, origin="third_party").model_dump_json() + "\n"
    )
    return d


def test_itunes_reviews_reads_the_public_feed_and_drops_names(tmp_path):
    def fetch(url, timeout):
        if "/lookup?" in url:
            return 200, json.dumps({"results": [{"trackId": 123}]}).encode()
        if "country=ke" in url or "/ke/" in url:
            return 403, b"nope"
        return 200, json.dumps({"feed": {"entry": [RSS_ENTRY]}}).encode()

    d = seed(tmp_path, "https://apps.apple.com/us/app/x/id123")
    runner.run_stage(
        "reviews",
        "itunes",
        d,
        tmp_path / "o",
        params={"fetch": fetch, "storefronts": "us,ke", "pause": 0},
    )
    got = runner.read_records(tmp_path / "o", Review)
    live = [r for r in got if not r.gap]
    assert len(live) == 1 and live[0].rating == 4 and live[0].country == "US"
    assert "Reviewer" not in json.dumps([r.model_dump() for r in got])
    assert [r.gap for r in got if r.gap] == ["blocked"]


def test_itunes_listing_writes_text_and_gap_records(tmp_path):
    def fetch(url, timeout):
        if "country=ke" in url:
            return 429, b"slow down"
        return 200, json.dumps(
            {
                "results": [
                    {
                        "trackName": "X",
                        "sellerName": "S",
                        "averageUserRating": 4.5,
                        "userRatingCount": 2,
                        "description": "D",
                        "version": "1",
                    }
                ]
            }
        ).encode()

    d = seed(tmp_path, "https://apps.apple.com/us/app/x/id123")
    runner.run_stage(
        "listings",
        "itunes",
        d,
        tmp_path / "o",
        params={
            "fetch": fetch,
            "storefronts": "us,ke",
            "corpus_dir": str(tmp_path / "c"),
        },
    )
    got = runner.read_records(tmp_path / "o", SourceDoc)
    assert sorted(r.gap or "ok" for r in got) == ["blocked", "ok"]
    text = next(Path(r.file).read_text() for r in got if r.file)
    assert "Rating: 4.5 from 2 ratings" in text


class FakeSort:
    NEWEST = "newest"


class FakePlay:
    Sort = FakeSort

    def __init__(self, fail_lang=None):
        self.fail_lang = fail_lang

    def reviews(self, app, lang, country, count, continuation_token, **kw):
        if lang == self.fail_lang:
            raise RuntimeError("403 refused")
        return (
            [
                {
                    "reviewId": "p1",
                    "at": datetime(2026, 11, 1),
                    "score": 2,
                    "content": "App exits when I scan a page.",
                    "appVersion": "3.1",
                    "thumbsUpCount": 4,
                    "replyContent": None,
                    "repliedAt": None,
                }
            ],
            None,
        )


def test_play_reviews_sweeps_languages_and_a_refusal_is_a_gap(tmp_path):
    d = seed(tmp_path, "https://play.google.com/store/apps/details?id=com.x")
    runner.run_stage(
        "reviews",
        "play",
        d,
        tmp_path / "o",
        params={
            "scraper": FakePlay(fail_lang="hi"),
            "fetch": lambda url, timeout: (200, b""),
            "langs": "en,hi",
            "pause": 0,
        },
    )
    got = runner.read_records(tmp_path / "o", Review)
    assert got[0].id == "p1" and got[0].gap is None and got[0].script == "latin"
    assert got[1].gap == "blocked" and got[1].app == "com.x"
    assert "Reviewer" not in json.dumps([r.model_dump() for r in got])


@pytest.mark.parametrize(
    ("provider", "url", "answer"),
    [
        ("play", "https://play.google.com/store/apps/details?id=com.gone", (404, b"")),
        (
            "itunes",
            "https://apps.apple.com/us/app/x/id404",
            (200, b'{"resultCount": 0, "results": []}'),
        ),
    ],
)
def test_a_delisted_app_is_a_gap_record_and_no_reviews(tmp_path, provider, url, answer):
    asked = []

    def fetch(looked_up, timeout):
        asked.append(looked_up)
        return answer

    class StillServes(FakePlay):  # Play hands out reviews for delisted packages
        def reviews(self, *a, **kw):
            raise AssertionError("reviews pulled for a delisted app")

    d = seed(tmp_path, url)
    runner.run_stage(
        "reviews",
        provider,
        d,
        tmp_path / "o",
        params={
            "fetch": fetch,
            "scraper": StillServes(fail_lang=None),
            "storefronts": "us,ke",
            "pause": 0,
        },
    )
    got = runner.read_records(tmp_path / "o", Review)
    assert [(r.gap, r.rating) for r in got] == [("absent", None)]
    assert not any("rss/customerreviews" in u for u in asked)


def test_play_listing_writes_a_text_view_and_a_gap(tmp_path):
    class S:
        def app(self, app, lang, country):
            if country == "ke":
                raise OSError("timeout")
            return {
                "title": "X",
                "installs": "10K+",
                "realInstalls": 11373,
                "score": 4.1,
                "ratings": 9,
                "reviews": 3,
                "version": "2",
                "lastUpdatedOn": "2026-01-01",
                "description": "D",
                "summary": "S",
            }

    d = seed(tmp_path, "https://play.google.com/store/apps/details?id=com.x")
    runner.run_stage(
        "listings",
        "play",
        d,
        tmp_path / "o",
        params={
            "scraper": S(),
            "storefronts": "en-us,en-ke",
            "corpus_dir": str(tmp_path / "c"),
            "pause": 0,
        },
    )
    got = runner.read_records(tmp_path / "o", SourceDoc)
    assert sorted(r.gap or "ok" for r in got) == ["blocked", "ok"]
    text = next(Path(r.file).read_text() for r in got if r.file)
    assert "real installs: 11373" in text


def test_theme_rules_tag_what_they_hit_and_count_once_per_review(tmp_path):
    rules_file = tmp_path / "reviews.yml"
    rules_file.write_text(
        yaml.safe_dump({"rules": {"crash": "exits|crash", "slow": "slow"}})
    )
    recs = [
        Review(id="a", source="google_play", app="x", text="it exits and is slow"),
        Review(id="b", source="google_play", app="x", text="fine"),
        Review(id="c", source="google_play", app="x", gap="blocked", text="exits"),
    ]
    tagged = reviews.tag(recs, reviews.rules(rules_file))
    assert [r.themes for r in tagged] == [["crash", "slow"], [], []]
    assert reviews.counts(tagged)["themes"] == {"crash": 1, "slow": 1}
    assert reviews.counts(tagged)["gap_records"] == 1


def test_script_of_separates_devanagari_and_mixed():
    assert reviews.script_of("काम नहीं करता") == "devanagari"
    assert reviews.script_of("app ठीक है") == "mixed"
    assert reviews.script_of("fine") == "latin"
