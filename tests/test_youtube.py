import json
import sys

import pytest

from teardown_kit import registry, runner
from teardown_kit.contracts import Seed, SourceDoc
from teardown_kit.providers import youtube
from teardown_kit.subject import seed_id

STUB = f"""#!{sys.executable}
import json, sys
a = sys.argv[1:]
if a[0].startswith(("ytsearch", "http")):
    for i, (t, ch, desc) in enumerate([
        ("Acme Bricks raises 5M", "Acme Bricks", "AI for real estate"),
        ("Podcast ep 3", "Some Pod", "Founder of Acme Bricks on underwriting"),
        ("Acme Bricks toy tower build", "Kids TV", "lego-like bricks"),
    ]):
        print(json.dumps(dict(id="vid"+str(i), title=t, channel=ch, description=desc)))
    sys.exit(0)
url = a[-1]; out = a[a.index("-o") + 1].replace("%(ext)s", "")
vid = url.rsplit("=", 1)[1]
if vid == "vid9":
    print("HTTP 429", file=sys.stderr); sys.exit(1)
json.dump(dict(title="T " + vid, channel="C", upload_date="20260102", description="d"), open(out + "info.json", "w"))
if vid == "vid0":
    open(out + "en.vtt", "w").write("WEBVTT\\n\\n00:00:00.000 --> 00:00:02.000\\nhello <c>there</c>\\n\\n00:00:02.000 --> 00:00:04.000\\nhello there\\n\\n" + "00:00:04.000 --> 00:00:09.000\\n" + "word " * 60 + "\\n")
elif vid == "vid2":
    open(out + "en.vtt", "w").write("WEBVTT\\n\\n00:00:00.000 --> 00:00:02.000\\nshort\\n")
"""


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch):
    for k in ("YT_DATA_API_KEY", "YOUTUBE_API_KEY"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def stub(tmp_path):
    p = tmp_path / "yt-dlp"
    p.write_text(STUB)
    p.chmod(0o755)
    return str(p)


def seeds_dir(tmp_path, urls, name="in"):
    d = tmp_path / name
    d.mkdir()
    (d / "s.jsonl").write_text(
        "".join(Seed(id=seed_id(u), url=u).model_dump_json() + "\n" for u in urls)
    )
    return d


def test_vtt_to_text_collapses_rolling_duplicates():
    vtt = "WEBVTT\nKind: captions\n\n00:00:00.000 --> 00:00:02.000\nhi <c>all</c>\n\n00:00:02.000 --> 00:00:03.000\nhi all\n&gt;&gt; next"
    assert youtube.vtt_to_text(vtt) == "hi all >> next"


def test_search_drops_namesakes_and_logs_why(tmp_path, stub):
    d = seeds_dir(tmp_path, ["https://acme-bricks.com"])
    dropped = tmp_path / "dropped.jsonl"
    runner.run_stage(
        "discover",
        "youtube_search",
        d,
        tmp_path / "o",
        params={
            "bin": stub,
            "queries": "q1|q2",
            "match": r"real estate|founder of acme bricks|toy",
            "vendor_channel": "^acme bricks",
            "exclude": "lego-like",
            "dropped_file": str(dropped),
        },
    )
    got = {r.title: r.origin for r in runner.read_records(tmp_path / "o", Seed)}
    assert got == {"Acme Bricks raises 5M": "vendor", "Podcast ep 3": "third_party"}
    (rec,) = [json.loads(x) for x in dropped.read_text().splitlines()]
    assert rec["title"] == "Acme Bricks toy tower build" and "namesake" in rec["reason"]


def test_transcript_gaps(tmp_path, stub):
    d = seeds_dir(
        tmp_path, [youtube.WATCH + v for v in ("vid0", "vid1", "vid2", "vid9")]
    )
    corpus = tmp_path / "corpus"
    runner.run_stage(
        "harvest",
        "youtube_transcript",
        d,
        tmp_path / "o",
        params={"bin": stub, "corpus_dir": str(corpus)},
    )
    got = {r.url[-4:]: r for r in runner.read_records(tmp_path / "o", SourceDoc)}
    assert {k: v.gap for k, v in got.items()} == {
        "vid0": None,
        "vid1": "absent",
        "vid2": "thin",
        "vid9": "blocked",
    }
    md = (corpus / f"{got['vid0'].id}.md").read_text()
    assert (
        md.startswith("# T vid0")
        and "- date: 2026-01-02" in md
        and "hello there word" in md
    )
    assert (
        not got["vid1"].file
        and "gap: absent" in (corpus / f"{got['vid1'].id}.block.txt").read_text()
    )


def test_registered():
    assert {p.name for p in registry.all_providers()} >= {
        "youtube_search",
        "youtube_transcript",
    }


def fake_api(path, query, key, timeout=30):
    assert key == "k" and path in ("search", "videos")
    if path == "search":
        assert (
            query["channelId"] == "UC" + "a" * 22
            if "channelId" in query
            else "q" in query
        )
        return {"items": [{"id": {"videoId": v}} for v in ("vid0", "vid5", "vid6")]}
    rows = {
        "vid0": (
            "Acme Bricks raises 5M",
            "Acme Bricks",
            "UC" + "a" * 22,
            "1234",
            "AI real estate",
        ),
        "vid5": ("Tower", "Kids", "UCkids", "9", "acme bricks lego"),
        "vid6": ("Talk", "Pod", "UCpod", "5", "no company here"),
    }
    return {
        "items": [
            {"id": v, "snippet": {"title": t, "channelTitle": c, "channelId": ci, "description": d, "publishedAt": "2026-02-10T09:00:00Z"},
             "statistics": {"viewCount": n}}
            for v, (t, c, ci, n, d) in rows.items()
        ]
    }  # fmt: skip


def test_api_path_is_primary_and_feeds_views_into_the_header(
    tmp_path, stub, monkeypatch
):
    monkeypatch.setenv("YT_DATA_API_KEY", "k")
    monkeypatch.setattr(youtube, "_api", fake_api)
    d = seeds_dir(tmp_path, ["https://acme-bricks.com"])
    runner.run_stage(
        "discover", "youtube_search", d, tmp_path / "o",
        params={"bin": "/nonexistent", "queries": "acme bricks|channel:UC" + "a" * 22, "match": "acme bricks",
                "exclude": "lego", "vendor_channel": "UC" + "a" * 22},
    )  # fmt: skip
    (seed,) = runner.read_records(
        tmp_path / "o", Seed
    )  # yt-dlp never ran: bin does not exist
    assert (seed.title, seed.origin) == ("Acme Bricks raises 5M", "vendor")
    runner.run_stage("harvest", "youtube_transcript", tmp_path / "o", tmp_path / "h",
                     params={"bin": stub, "corpus_dir": str(tmp_path / "c")})  # fmt: skip
    (doc,) = runner.read_records(tmp_path / "h", SourceDoc)
    md = (tmp_path / "c" / f"{doc.id}.md").read_text()
    assert (
        "- views: 1234" in md
        and "- date: 2026-02-10" in md
        and "\n- channel: Acme Bricks\n" in md
    )


def test_api_error_does_not_leak_the_key(monkeypatch):
    from urllib.error import HTTPError

    def boom(*a, **kw):
        raise HTTPError("https://x/y?key=SECRET", 403, "quota", {}, None)

    monkeypatch.setattr(youtube, "urlopen", boom)
    with pytest.raises(RuntimeError) as e:
        youtube._api("search", {}, "SECRET")
    assert "SECRET" not in str(e.value) and "403" in str(e.value)
