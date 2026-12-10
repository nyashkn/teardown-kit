import json
import shutil
import stat
import subprocess

import pytest

from teardown_kit import runner
from teardown_kit.contracts import MODELS, Screen, Seed, SourceDoc
from teardown_kit.providers import gemini_decisions, screens, video_frames  # noqa: F401 - register
from teardown_kit.providers.parallel_decisions import HttpError
from teardown_kit.subject import seed_id

needs_ffmpeg = pytest.mark.skipif(
    not shutil.which("ffmpeg"), reason="ffmpeg not installed"
)


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def write_in(tmp_path, recs, name="in"):
    d = tmp_path / name
    d.mkdir()
    (d / "s.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in recs))
    return d


def stub_bin(tmp_path, name, body):
    p = tmp_path / name
    p.write_text("#!/bin/bash\n" + body)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def test_screen_is_a_contract_model():
    assert MODELS["Screen"] is Screen


@needs_ffmpeg
def test_capture_keeps_fold_full_sections_and_wide_images_and_gaps(tmp_path):
    ff(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=800x2500",
        "-frames:v",
        "1",
        str(tmp_path / "page.png"),
    )
    ff(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=1300x700",
        "-frames:v",
        "1",
        str(tmp_path / "wide.png"),
    )
    ff(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=s=300x300",
        "-frames:v",
        "1",
        str(tmp_path / "small.png"),
    )
    blobs = {
        "https://shot/p.png": (tmp_path / "page.png").read_bytes(),
        "https://x.com/img-1280.webp": (tmp_path / "wide.png").read_bytes(),
        "https://x.com/small-300.png": (tmp_path / "small.png").read_bytes(),
        "https://x.com/og.jpg": (
            tmp_path / "wide.png"
        ).read_bytes(),  # same bytes as img-1280: kept once
    }
    fc = stub_bin(
        tmp_path,
        "firecrawl",
        r"""url=$2; out=""
while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done
case $url in
  *fail*) echo boom >&2; exit 1 ;;
  *gone*) echo '{"screenshot":"https://shot/p.png","metadata":{"title":"Page not found"}}' > "$out" ;;
  *) echo '{"screenshot":"https://shot/p.png","images":["/img-640.webp","/img-1280.avif","/img-1280.webp","/logo.svg","/small-300.png","/img-blur.avif"],"metadata":{"title":"X","og:image":"/og.jpg"}}' > "$out" ;;
esac
""",
    )
    urls = ["https://x.com/ok", "https://x.com/fail", "https://x.com/gone"]
    d = write_in(tmp_path, [Seed(id=seed_id(u), url=u) for u in urls])
    runner.run_stage(
        "capture",
        "screens",
        d,
        tmp_path / "o",
        params={
            "bin": fc,
            "out_dir": str(tmp_path / "img"),
            "fetch": blobs.__getitem__,
        },
    )
    got = runner.read_records(tmp_path / "o", Screen)
    by = {u: [s for s in got if s.url == u] for u in urls}
    assert [(s.gap, s.file) for s in by[urls[1]] + by[urls[2]]] == [
        ("blocked", ""),
        ("absent", ""),
    ]
    ok = by[urls[0]]
    variants = sorted(s.variant for s in ok)
    assert variants == [
        "fold",
        "full",
        "page_image",
        "section",
        "section",
    ]  # 100 px tail dropped; og.jpg == img-1280 deduped
    assert {s.variant: s.height for s in ok if s.variant in ("fold", "full")} == {
        "fold": 1080,
        "full": 2500,
    }
    (img,) = (s for s in ok if s.variant == "page_image")
    assert (img.width, img.image_url) == (1300, "https://x.com/img-1280.webp")


def make_video(tmp_path):
    ff(
        "-filter_complex",
        "color=red:s=320x240:d=4:r=10[a];color=blue:s=320x240:d=4:r=10[b];color=green:s=320x240:d=4:r=10[c];[a][b][c]concat=n=3:v=1:a=0",
        "-pix_fmt", "yuv420p", str(tmp_path / "v.mp4"),
    )  # fmt: skip


@needs_ffmpeg
def test_frames_takes_scene_changes_only_from_vendor_videos(tmp_path):
    make_video(tmp_path)
    yt = stub_bin(
        tmp_path,
        "yt-dlp",
        f"""out=""
while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done
cp {tmp_path}/v.mp4 "${{out/%(ext)s/mp4}}"
""",
    )
    docs = [
        SourceDoc(
            id="a",
            url="https://www.youtube.com/watch?v=AAA",
            file="",
            sha256="",
            origin="vendor",
        ),
        SourceDoc(
            id="b",
            url="https://www.youtube.com/watch?v=BBB",
            file="",
            sha256="",
            origin="third_party",
        ),
    ]
    d = write_in(tmp_path, docs)
    runner.run_stage(
        "frames",
        "video_frames",
        d,
        tmp_path / "o",
        params={"bin": yt, "out_dir": str(tmp_path / "f")},
    )
    got = runner.read_records(tmp_path / "o", Screen)
    assert [s.source_video for s in got] == [
        "https://www.youtube.com/watch?v=AAA"
    ] * 3  # third party skipped
    assert [round(s.t_seconds) for s in got] == [0, 4, 8]
    assert (
        got[1].url.endswith("&t=4s")
        and got[1].kind == "video_frame"
        and got[1].width == 320
    )
    runner.run_stage(
        "frames",
        "video_frames",
        d,
        tmp_path / "o2",
        force=True,
        params={"bin": yt, "out_dir": str(tmp_path / "f2"), "max_frames": 2},
    )
    assert [
        round(s.t_seconds) for s in runner.read_records(tmp_path / "o2", Screen)
    ] == [0, 8]  # thinned evenly


@needs_ffmpeg
def test_frames_every_n_seconds_ignores_scenes_and_height_only_scales_down(tmp_path):
    make_video(tmp_path)
    yt = stub_bin(
        tmp_path,
        "yt-dlp",
        f"""out=""
while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done
cp {tmp_path}/v.mp4 "${{out/%(ext)s/mp4}}"
""",
    )
    docs = [
        SourceDoc(id="a", url="https://www.youtube.com/watch?v=AAA", file="", sha256="", origin="vendor"),
        SourceDoc(id="b", url="https://www.youtube.com/watch?v=BBB", file="", sha256="", origin="third_party"),
    ]  # fmt: skip
    d = write_in(tmp_path, docs)

    def frames(out, **params):
        runner.run_stage(
            "frames", "video_frames", d, tmp_path / out,
            params={"bin": yt, "out_dir": str(tmp_path / f"img-{out}"), **params},
        )  # fmt: skip
        return runner.read_records(tmp_path / out, Screen)

    got = frames("every", every=5)
    assert [round(s.t_seconds) for s in got] == [
        0,
        5,
        10,
    ]  # on a clock, not at the scene changes (4 and 8)
    assert {s.source_video for s in got} == {
        "https://www.youtube.com/watch?v=AAA"
    }  # vendor_only still holds
    assert got[1].url.endswith("&t=5s") and got[1].width == 320
    thinned = frames("thin", every=5, max_frames=2)
    assert [round(s.t_seconds) for s in thinned] == [
        0,
        10,
    ]  # an explicit max_frames still thins
    small = frames("small", every=5, height=120)
    assert [(s.width, s.height) for s in small] == [(160, 120)] * 3
    assert {s.height for s in frames("tall", height=1000)} == {
        240
    }  # a ceiling, never a scale-up; scene mode too
    third = frames("both", every=5, vendor_only="false")
    assert len(third) == 6  # both videos when vendor_only is off


def test_frames_failed_download_is_a_gap_not_a_crash(tmp_path):
    yt = stub_bin(tmp_path, "yt-dlp", "echo 'HTTP Error 429' >&2; exit 1\n")
    d = write_in(
        tmp_path,
        [
            SourceDoc(
                id="a",
                url="https://www.youtube.com/watch?v=AAA",
                file="",
                sha256="",
                origin="vendor",
            )
        ],
    )
    runner.run_stage(
        "frames",
        "video_frames",
        d,
        tmp_path / "o",
        params={"bin": yt, "out_dir": str(tmp_path / "f")},
    )
    (s,) = runner.read_records(tmp_path / "o", Screen)
    assert (s.gap, s.file) == ("blocked", "") and "429" in (
        tmp_path / "f/AAA.block.txt"
    ).read_text()


BLOCKS = [
    {"id": "asset-valuation", "name": "Asset valuation", "position": "04"},
    {"id": "data-intake", "name": "Data intake"},
]


def screen(tmp_path, name, **kw):
    f = tmp_path / f"{name}.jpg"
    f.write_bytes(b"\xff\xd8fake" + name.encode())
    return Screen(
        id=name, url="https://x.com", file=str(f), kind="web_page", sha256=name, **kw
    )


def ans_kind(choice, conf):
    return {
        "type": "choice",
        "choice": choice,
        "confidence": conf,
        "probabilities": {choice: conf},
    }


def run_classify(tmp_path, recs, answers):
    seen = []

    def transport(url, headers, body, timeout):
        seen.append(body)
        a = answers[len(seen) - 1]
        if isinstance(a, Exception):
            raise a
        return {"answers": a}

    bf = tmp_path / "blocks.jsonl"
    bf.write_text("".join(json.dumps(b) + "\n" for b in BLOCKS))
    d = write_in(tmp_path, recs)
    runner.run_stage(
        "classify_image", "gemini_decisions", d, tmp_path / "o",
        params={"transport": transport, "blocks_file": str(bf), "concurrency": 1, "retries": 0},
    )  # fmt: skip
    return runner.read_records(tmp_path / "o", Screen), seen


def test_classify_sets_fields_flags_low_confidence_and_refusals(tmp_path):
    recs = [
        screen(tmp_path, "good"),
        screen(tmp_path, "low"),
        screen(tmp_path, "refused"),
        screen(tmp_path, "rejected"),
        Screen(
            id="gap",
            url="https://x.com/g",
            file="",
            kind="web_page",
            sha256="",
            gap="blocked",
        ),
    ]
    good = {
        "kind": ans_kind("product_ui", 0.9),
        "block": ans_kind("asset-valuation", 0.7),
        "text": {"type": "noul", "noul": 0.95, "confidence": 0.95},
    }
    low = {
        "kind": ans_kind("other", 0.4),
        "block": ans_kind("none", 0.5),
        "text": {"type": "noul", "noul": 0.1, "confidence": 0.9},
    }
    refused = {"kind": {"type": "refusal"}, "block": {"type": "refusal"}}
    got, seen = run_classify(
        tmp_path, recs, [good, low, refused, HttpError(400, "bad image")]
    )
    by = {s.id: s for s in got}
    assert (
        by["good"].image_kind,
        by["good"].block_id,
        by["good"].confidence,
        by["good"].has_text,
        by["good"].flagged,
    ) == ("product_ui", "asset-valuation", 0.9, 0.95, False)
    assert (by["low"].image_kind, by["low"].block_id, by["low"].flagged) == (
        "other",
        None,
        True,
    )  # kept, flagged, 'none' -> None
    assert (by["refused"].image_kind, by["refused"].flagged) == (
        None,
        True,
    )  # refusal: no guess
    assert (by["rejected"].image_kind, by["rejected"].flagged) == (None, True)
    assert (
        by["gap"].gap == "blocked" and not by["gap"].flagged and len(seen) == 4
    )  # gap records are not sent
    q = seen[0]["questions"]
    assert set(q["block"]["criteria"]) == {"asset-valuation", "data-intake", "none"}
    assert seen[0]["model"] == "google/gemini-decision-1"
    assert seen[0]["state"][1]["image_url"] == {
        "url": seen[0]["state"][1]["image_url"]["url"],
        "detail": "high",
    }
    assert seen[0]["state"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_classify_auth_failure_stops_the_run(tmp_path):
    with pytest.raises(HttpError):
        gemini_decisions.classify_one(
            screen(tmp_path, "x"), BLOCKS,
            {"transport": lambda *a: (_ for _ in ()).throw(HttpError(401)), "key": "", "model": "m", "url": "u", "timeout": 1, "retries": 0, "flag_below": 0.6},
        )  # fmt: skip


BANNED = (
    "real-estate", "real estate", "estate", "property", "investment", "valuation", "ic memo", "skyline", "buildings",
)  # fmt: skip
NEUTRAL_BLOCKS = [{"id": "intake", "name": "Intake", "position": "01 first use"}]


def sent_body(tmp_path, **p):
    seen = []

    def transport(url, headers, body, timeout):
        seen.append(body)
        return {"answers": {}}

    gemini_decisions.classify_one(
        screen(tmp_path, "x"), NEUTRAL_BLOCKS,
        {"transport": transport, "key": "", "model": "m", "url": "u", "timeout": 1, "retries": 0, "flag_below": 0.6, **p},
    )  # fmt: skip
    return seen[0]


def test_classify_prompt_names_no_domain_by_default(tmp_path):
    body = sent_body(tmp_path)
    sent = (json.dumps(body["state"][0]) + json.dumps(body["questions"])).lower()
    assert [w for w in BANNED if w in sent] == []
    assert (
        "videos of the subject." in sent
    )  # the subject is a parameter, never a vendor type


def test_classify_prompt_takes_subject_domain_and_kinds_from_params(tmp_path):
    kinds = tmp_path / "kinds.yml"
    kinds.write_text(
        "product_ui: the app itself\nclassroom_photo: a photo of a classroom\n"
    )
    body = sent_body(
        tmp_path, subject="Acme", domain="a K-12 AI platform", kinds=gemini_decisions.load_kinds(kinds)
    )  # fmt: skip
    text = body["state"][0]["text"]
    assert "videos of Acme, a K-12 AI platform." in text
    assert (
        "- classroom_photo: a photo of a classroom" in text
        and "document_or_report_mockup" not in text
    )
    assert list(body["questions"]["kind"]["criteria"]) == [
        "product_ui",
        "classroom_photo",
    ]
    kinds.write_text("- just a list\n")
    with pytest.raises(ValueError, match="mapping of kind id"):
        gemini_decisions.load_kinds(kinds)
    assert gemini_decisions.load_kinds(None) is gemini_decisions.KINDS


def test_media_stem_uses_the_v_fragment_then_the_query_then_the_path():
    from teardown_kit.providers._screen_media import media_stem

    assert media_stem("https://x.test/lesson/v1.mp4#v=abc") == "abc"
    assert (
        media_stem("https://x.test/lesson/v1.mp4") == "v1"
    )  # a direct mp4 keeps a file stem, never the whole URL
    assert media_stem("https://www.youtube.com/watch?v=AAA") == "AAA"
    assert media_stem("https://youtu.be/BBB") == "BBB"


@needs_ffmpeg
def test_og_image_as_a_list_is_fetched(tmp_path):
    import json as _json

    page = tmp_path / "page.png"
    ff("-f", "lavfi", "-i", "testsrc2=s=800x300", "-frames:v", "1", str(page))
    wide = tmp_path / "wide.png"
    ff("-f", "lavfi", "-i", "testsrc2=s=900x400", "-frames:v", "1", str(wide))
    rjson = tmp_path / "r.json"
    rjson.write_text(
        _json.dumps(
            {
                "screenshot": "https://shot/p.png",
                "images": [],
                "metadata": {"title": "X", "og:image": ["https://x.com/og.jpg"]},
            }
        )
    )
    blobs = {
        "https://shot/p.png": page.read_bytes(),
        "https://x.com/og.jpg": wide.read_bytes(),
    }
    binary = stub_bin(
        tmp_path,
        "firecrawl",
        f"""out=""
while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done
cp {rjson} "$out"
""",
    )
    d = write_in(tmp_path, [Seed(id="s", url="https://x.com")])
    runner.run_stage(
        "capture",
        "screens",
        d,
        tmp_path / "o",
        params={
            "bin": binary,
            "out_dir": str(tmp_path / "c"),
            "fetch": blobs.get,
            "slice_height": "0",
        },
    )
    got = runner.read_records(tmp_path / "o", Screen)
    assert any(s.image_url == "https://x.com/og.jpg" for s in got)


@needs_ffmpeg
def test_every_auto_is_one_frame_every_six_seconds(tmp_path):
    make_video(tmp_path)  # 12 s
    yt = stub_bin(
        tmp_path,
        "yt-dlp",
        f"""out=""
while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done
cp {tmp_path}/v.mp4 "${{out/%(ext)s/mp4}}"
""",
    )
    d = write_in(
        tmp_path,
        [
            SourceDoc(
                id="a",
                url="https://www.youtube.com/watch?v=AAA",
                file="",
                sha256="",
                origin="vendor",
            )
        ],
    )
    runner.run_stage(
        "frames",
        "video_frames",
        d,
        tmp_path / "o",
        params={"bin": yt, "out_dir": str(tmp_path / "f"), "every": "auto"},
    )
    assert [
        round(s.t_seconds) for s in runner.read_records(tmp_path / "o", Screen)
    ] == [
        0,
        6,
    ]
