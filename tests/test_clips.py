import json
import shutil
import stat
import subprocess

import pytest

from teardown_kit import funnel, moments, runner
from teardown_kit.contracts import MODELS, Clip, Moment, Screen, SourceDoc
from teardown_kit.providers import clip_frames, decide_moments, video_segments  # noqa: F401 - register
from teardown_kit.providers._screen_media import dims, file_seconds
from teardown_kit.providers.video_segments import cut, plan_segments

needs_ffmpeg = pytest.mark.skipif(
    not shutil.which("ffmpeg"), reason="ffmpeg not installed"
)
AAA, BBB = "https://www.youtube.com/watch?v=AAA", "https://www.youtube.com/watch?v=BBB"
BANK = """
questions:
  - {id: step, type: choice, text: "Which step?", options: {join: "Join page", chat: "Chat"}}
  - {id: legible, type: noul, text: "Legible?", options: {true: "Readable", false: "Not readable"}}
"""
SURE = {
    "step": {"type": "choice", "choice": "chat", "confidence": 0.9},
    "legible": {"type": "noul", "noul": 0.95},
}


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def make_video(path, seconds, size="320x240", audio=False):
    sound = ["-f", "lavfi", "-i", f"sine=d={seconds}", "-shortest"] if audio else []
    ff("-f", "lavfi", "-i", f"testsrc2=s={size}:r=10:d={seconds}", *sound, "-pix_fmt", "yuv420p", str(path))  # fmt: skip


def stub_yt(tmp_path, source, seconds=70):
    """yt-dlp stand-in: `--print duration` answers `seconds`; a download copies `source`; BBB fails with a 429."""
    p = tmp_path / "yt-dlp"
    p.write_text(
        f"""#!/bin/bash
case "$*" in
  *BBB*) echo 'HTTP Error 429' >&2; exit 1 ;;
  *--print*) echo {seconds} ;;
  *) out=""; while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done
     cp {source} "$(echo "$out" | sed 's/%(ext)s/mp4/')" ;;
esac
"""
    )
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def doc(url, origin="vendor"):
    return SourceDoc(id=url[-3:], url=url, file="", sha256="", origin=origin)


def write_in(tmp_path, recs, name):
    d = tmp_path / name
    d.mkdir()
    (d / "s.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in recs))
    return d


def stage(tmp_path, name, provider, recs, out, **params):
    d = write_in(tmp_path, recs, f"in-{out}")
    ms = runner.run_stage(name, provider, d, tmp_path / out, params=params)
    assert all(m.status != "failed" for m in ms), [m.error for m in ms]
    return ms


def test_clip_is_a_contract_model():
    assert MODELS["Clip"] is Clip and MODELS["Moment"] is Moment


@pytest.mark.parametrize(
    ("duration", "seg", "overlap", "want"),
    [
        (100, 30, 5, [(0, 30), (25, 55), (50, 80), (75, 100)]),
        (30, 30, 5, [(0, 30)]),  # one clip: another would only repeat the overlap
        (31, 30, 5, [(0, 30), (25, 31)]),  # one more second is a new, short clip
        (5, 30, 5, [(0, 5)]),
        (0, 30, 5, []),
        (60, 20, 0, [(0, 20), (20, 40), (40, 60)]),
        (12.5, 10, 2.5, [(0, 10), (7.5, 12.5)]),
    ],
)
def test_plan_segments_cover_the_video_with_the_overlap_and_no_tail_that_only_repeats_it(
    duration, seg, overlap, want
):
    assert plan_segments(duration, seg, overlap) == want


@pytest.mark.parametrize(("seg", "overlap"), [(30, 30), (30, 35), (30, -1)])
def test_plan_segments_rejects_an_overlap_that_never_advances(seg, overlap):
    with pytest.raises(ValueError, match="longer than overlap"):
        plan_segments(100, seg, overlap)


@needs_ffmpeg
def test_segment_cuts_overlapping_mp4_clips_and_records_gaps(tmp_path):
    make_video(tmp_path / "v.mp4", 70, audio=True)
    yt = stub_yt(tmp_path, tmp_path / "v.mp4")
    docs = [
        doc(AAA),
        doc(BBB),
        doc("https://www.youtube.com/watch?v=CCC", "third_party"),
    ]
    stage(tmp_path, "segment", "video_segments", docs, "seg", bin=yt, out_dir=str(tmp_path / "clips"), vendor_only="false", keep_video=str(tmp_path / "keep"))  # fmt: skip
    got = runner.read_records(tmp_path / "seg", Clip)
    ok = [c for c in got if c.url == AAA]
    assert [(c.start_s, c.end_s) for c in ok] == [(0, 30), (25, 55), (50, 70)]
    for c in ok:
        assert abs(file_seconds(c.file) - (c.end_s - c.start_s)) < 0.6
        assert c.file.endswith(".mp4") and c.sha256 and c.origin == "vendor"
        assert dims(c.file) == (320, 240) and c.source_file == str(
            tmp_path / "keep" / "AAA.mp4"
        )
        audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", c.file], check=False, capture_output=True, text=True)  # fmt: skip
        assert audio.stdout.strip() == ""  # no audio unless asked
    assert len({c.id for c in got}) == len(got)
    (gap,) = [c for c in got if c.url == BBB]
    assert (gap.gap, gap.file) == ("blocked", "")
    assert "429" in (tmp_path / "clips" / "BBB.block.txt").read_text()
    assert (
        len([c for c in got if c.url.endswith("CCC")]) == 3
    )  # third-party too, once vendor_only is off
    stage(
        tmp_path,
        "segment",
        "video_segments",
        docs,
        "vendor",
        bin=yt,
        out_dir=str(tmp_path / "clips2"),
    )
    assert {c.url for c in runner.read_records(tmp_path / "vendor", Clip)} == {
        AAA,
        BBB,
    }  # vendor_only is the default


@needs_ffmpeg
def test_cut_shrinks_height_and_frame_rate_until_the_clip_fits(tmp_path):
    make_video(tmp_path / "big.mp4", 4, "640x480")
    p = {"height": 480, "fps": 10, "crf": 28, "audio": False, "max_bytes": 10**9}
    free = tmp_path / "free.mp4"
    assert cut(tmp_path / "big.mp4", 0, 4, free, p) and dims(free) == (640, 480)
    tight = tmp_path / "tight.mp4"
    assert cut(
        tmp_path / "big.mp4", 0, 4, tight, {**p, "max_bytes": free.stat().st_size // 2}
    )
    assert tight.stat().st_size <= free.stat().st_size // 2
    smallest = tmp_path / "smallest.mp4"
    assert cut(
        tmp_path / "big.mp4", 0, 4, smallest, {**p, "max_bytes": 1}
    )  # nothing fits: the smallest try stays
    assert dims(smallest)[1] == 168  # 480 x 0.35


def test_segment_whole_sends_the_public_url_and_downloads_nothing(tmp_path):
    yt = tmp_path / "yt-dlp"
    yt.write_text(
        '#!/bin/bash\ncase "$*" in *--print*) echo 321 ;; *) echo "a download" >&2; exit 9 ;; esac\n'
    )
    yt.chmod(yt.stat().st_mode | stat.S_IEXEC)
    durations = tmp_path / "durations.json"
    durations.write_text(json.dumps({AAA: 79.0}))
    stage(tmp_path, "segment", "video_segments", [doc(AAA), doc("https://www.youtube.com/watch?v=DDD")], "whole", bin=str(yt), whole="true", durations=str(durations))  # fmt: skip
    a, d = runner.read_records(tmp_path / "whole", Clip)
    assert (a.file, a.sha256, a.start_s, a.end_s, a.origin, a.gap) == (
        "",
        "",
        0.0,
        79.0,
        "vendor",
        None,
    )
    assert (
        d.end_s == 321.0
    )  # not in the file: asked of yt-dlp's metadata, never downloaded


def test_segment_dry_run_counts_requests_and_prices_both_plans_without_downloading(
    tmp_path, capsys
):
    bank = tmp_path / "bank.yml"
    bank.write_text(BANK)
    durations = tmp_path / "durations.json"
    durations.write_text(json.dumps({AAA: 100.0, BBB: 1000.0}))
    ms = stage(tmp_path, "segment", "video_segments", [doc(AAA), doc(BBB, "third_party")], "out", bin="/nonexistent/yt-dlp", vendor_only="false", durations=str(durations), dry_run="true", bank=str(bank), context_tokens="50000")  # fmt: skip
    assert [m.status for m in ms] == ["skipped"] and not list(
        (tmp_path / "out").iterdir()
    )
    text = capsys.readouterr().out
    n = sum(len(plan_segments(s)) for s in (100, 1000))
    assert "whole       2 requests, 1,100 s of video" in text
    assert f"segments    {n:,} requests of 30 s with 5 s overlap" in text
    assert (
        "100 input tokens per second of video" in text
        and "$0.1 per million input tokens" in text
    )
    assert "OVER THE CONTEXT" in text  # 1,000 s x 100 tokens > the 50,000 given


def make_clip(tmp_path, name, start, end, *, video=AAA, source=None, size="320x240"):
    f = tmp_path / f"{name}.mp4"
    make_video(f, end - start, size)
    return Clip(id=name, url=video, start_s=start, end_s=end, file=str(f), sha256=name, origin="vendor", source_file=source)  # fmt: skip


@needs_ffmpeg
def test_clip_frames_are_timed_in_the_whole_video_and_come_from_the_original_when_kept(
    tmp_path,
):
    make_video(tmp_path / "orig.mp4", 70, "640x480")
    c1 = make_clip(
        tmp_path, "c1", 25, 55, size="160x120", source=str(tmp_path / "orig.mp4")
    )
    c2 = c1.model_copy(update={"id": "c2", "source_file": None})
    stage(
        tmp_path,
        "frames",
        "clip_frames",
        [c1],
        "f1",
        out_dir=str(tmp_path / "i1"),
        every=5,
    )
    stage(
        tmp_path,
        "frames",
        "clip_frames",
        [c2],
        "f2",
        out_dir=str(tmp_path / "i2"),
        every=5,
    )
    a, b = (
        runner.read_records(tmp_path / "f1", Screen),
        runner.read_records(tmp_path / "f2", Screen),
    )
    assert (
        [s.t_seconds for s in a] == [25, 30, 35, 40, 45, 50] == [s.t_seconds for s in b]
    )
    assert (
        a[1].url == f"{AAA}&t=30s"
        and a[1].source_video == AAA
        and a[1].kind == "video_frame"
    )
    assert {s.height for s in a} == {480} and {s.height for s in b} == {
        120
    }  # the original, or the small clip
    overlap = c1.model_copy(update={"id": "c1b", "start_s": 45, "end_s": 55})
    stage(tmp_path, "frames", "clip_frames", [c1, overlap], "f3", out_dir=str(tmp_path / "i3"), every=5, height=240)  # fmt: skip
    got = runner.read_records(tmp_path / "f3", Screen)
    assert [s.t_seconds for s in got] == [25, 30, 35, 40, 45, 50] and {
        s.height for s in got
    } == {240}  # shared frames once
    gone = Clip(id="g", url=AAA, start_s=0, end_s=30, file=str(tmp_path / "gone.mp4"))
    stage(tmp_path, "frames", "clip_frames", [gone], "f4", out_dir=str(tmp_path / "i4"))
    (g,) = runner.read_records(tmp_path / "f4", Screen)
    assert (g.gap, g.file) == ("blocked", "")


class Fake:
    """A decisions endpoint that records every request body."""

    def __init__(self, answers=SURE, by_model=None):
        self.answers, self.by_model, self.calls = answers, by_model or {}, []

    def __call__(self, url, headers, body, timeout):
        self.calls.append(body)
        a = self.by_model.get(body["model"], self.answers)
        return {
            "answers": {k: a[k] for k in body["questions"] if k in a},
            "usage": {"input_tokens": 3000, "cost": 0.0003},
        }


def fake_clip(tmp_path, name, start, end, data=b"\x00\x00\x00 ftypmp42fake"):
    f = tmp_path / f"{name}.mp4"
    f.write_bytes(data + name.encode())
    return Clip(
        id=name,
        url=AAA,
        start_s=start,
        end_s=end,
        file=str(f),
        sha256=name,
        origin="third_party",
    )


def decide(tmp_path, recs, fake, *, out="m", force=False, **params):
    bank = tmp_path / "bank.yml"
    bank.write_text(BANK)
    params = {"bank": str(bank), "transport": fake, "cache_dir": str(tmp_path / "cache"), "send": True, "concurrency": 1, "retries": 0, **params}  # fmt: skip
    ms = runner.run_stage("moments", "decide_clips", write_in(tmp_path, recs, f"in-{out}"), tmp_path / out, params=params, force=force)  # fmt: skip
    assert all(m.status != "failed" for m in ms), [m.error for m in ms]
    return runner.read_records(tmp_path / out, Moment)


def test_a_clip_goes_as_a_base64_mp4_and_a_whole_video_as_its_public_url(tmp_path):
    fake = Fake()
    whole = Clip(id="w", url=BBB, end_s=600.0, origin="vendor")
    c, w = decide(
        tmp_path, [fake_clip(tmp_path, "c", 25, 55), whole], fake, subject="Acme"
    )
    clip_body, whole_body = fake.calls
    text, part = clip_body["state"]
    assert part["type"] == "video_url" and part["video_url"]["url"].startswith(
        "data:video/mp4;base64,"
    )
    assert text.startswith(
        "A short video clip taken from a video about Acme."
    ) and text.endswith("CLIP:")
    assert whole_body["state"][1] == {
        "type": "video_url",
        "video_url": {"url": BBB},
    }  # no download, no base64
    assert whole_body["state"][0].startswith(
        "A whole video about Acme."
    ) and whole_body["state"][0].endswith("VIDEO:")
    assert list(clip_body["questions"]) == [
        "step",
        "legible",
    ]  # the same bank as for images
    assert (c.kind, c.start_s, c.end_s, c.t_seconds, c.source_video, c.origin) == (
        "video_clip",
        25,
        55,
        None,
        AAA,
        "third_party",
    )
    assert (
        c.url == f"{AAA}&t=25s" and c.answers["step"].value == "chat" and c.flags == []
    )
    assert (w.kind, w.start_s, w.end_s, w.origin) == (
        "video_whole",
        0.0,
        600.0,
        "vendor",
    )


def test_a_clip_too_big_for_the_request_or_missing_is_flagged_and_not_sent(tmp_path):
    fake = Fake()
    big = fake_clip(tmp_path, "big", 0, 30, data=b"x" * 200_000)
    gone = Clip(
        id="gone", url=AAA, start_s=0, end_s=30, file=str(tmp_path / "gone.mp4")
    )
    got = decide(
        tmp_path, [big, gone, fake_clip(tmp_path, "ok", 25, 55)], fake, max_mb="0.1"
    )
    assert (
        got[0].flags[0].startswith("too_big:")
        and got[1].flags == ["no_clip"]
        and got[2].flags == []
    )
    assert len(fake.calls) == 1 and got[2].answers


def test_clip_requests_are_capped_and_each_clip_is_asked_once_per_bank_and_file(
    tmp_path, capsys
):
    fake = Fake()
    recs = [fake_clip(tmp_path, f"c{i}", i * 25, i * 25 + 30) for i in range(5)]
    got = decide(tmp_path, recs, fake, cap=2)
    assert len(fake.calls) == 2 and [m.flags for m in got] == [
        [],
        [],
        *[["not_sent:cap"]] * 3,
    ]
    assert "STOPPED SENDING at cap=2: 3 items not sent" in capsys.readouterr().err
    decide(
        tmp_path, recs, fake, out="m2"
    )  # no cap: only the clips not yet answered go out
    assert len(fake.calls) == 5
    decide(
        tmp_path, recs, fake, out="m3", cap=1
    )  # everything is in the cache: the cap is not even reached
    assert len(fake.calls) == 5
    recs[0] = fake_clip(tmp_path, "c0", 0, 30, data=b"re-cut").model_copy(
        update={"sha256": "re-cut"}
    )
    decide(tmp_path, recs, fake, out="m4")  # the same clip id with another file
    assert len(fake.calls) == 6
    decide(tmp_path, recs, fake, out="m5", force=True)
    assert len(fake.calls) == 11  # --force asks every clip again


def test_an_uncertain_clip_answer_is_re_asked_of_the_stronger_model_with_the_same_clip(
    tmp_path,
):
    weak = {
        "step": {"type": "choice", "choice": "join", "confidence": 0.3},
        "legible": {"type": "noul", "noul": 0.9},
    }
    strong = {"step": {"type": "choice", "choice": "chat", "confidence": 0.95}}
    fake = Fake(by_model={"google/gemini-decision-1": weak, "big": strong})
    (m,) = decide(tmp_path, [fake_clip(tmp_path, "c", 0, 30)], fake, escalate_to="big")
    first, second = fake.calls
    assert (second["model"], list(second["questions"])) == ("big", ["step"]) and second[
        "state"
    ][1] == first["state"][1]
    assert (m.answers["step"].value, m.answers["step"].model) == ("chat", "big")
    assert m.answers["legible"].model == "google/gemini-decision-1"


def test_the_plan_prices_video_by_the_second_and_sends_nothing_without_send(
    tmp_path, capsys
):
    clips = [fake_clip(tmp_path, f"c{i}", i * 25, i * 25 + 30) for i in range(4)]
    clips.append(Clip(id="w", url=BBB, end_s=600.0))
    (tmp_path / "bank.yml").write_text(BANK)
    never = Fake()
    ms = runner.run_stage("moments", "decide_clips", write_in(tmp_path, clips, "in-plan"), tmp_path / "plan", params={"bank": str(tmp_path / "bank.yml"), "transport": never, "escalate_to": "big"})  # fmt: skip
    assert [m.status for m in ms] == ["skipped"] and never.calls == []
    out = capsys.readouterr().out
    assert (
        "PLAN ONLY" in out
        and "add --param send=true to send" in out
        and "5 to send (4 clip, 1 video)" in out
    )
    line = next(ln for ln in out.splitlines() if ln.startswith("video cost"))
    assert (
        "5 requests, 720 s of video" in line
    )  # 4 x 30 s of clips + a 600 s whole video
    assert (
        "100 tokens per second of video" in line and "$0.1 per million tokens" in line
    )
    assert "escalation adds up to 5 more requests at big's own price" in line


@needs_ffmpeg
def test_picked_clips_are_judged_frame_by_frame_and_the_best_frame_comes_from_the_second_pass(
    tmp_path,
):
    make_video(tmp_path / "orig.mp4", 60)
    clips = [make_clip(tmp_path, n, a, b, source=str(tmp_path / "orig.mp4")) for n, a, b in (("c1", 0, 30), ("c2", 25, 55))]  # fmt: skip
    bank = tmp_path / "bank3.yml"
    bank.write_text(
        BANK
        + '  - {id: live_ui, type: noul, text: "Live?", options: {true: "Live", false: "Not live"}}\n'
    )
    seen = []

    def transport(url, headers, body, timeout):
        part = body["state"][1]
        if (
            part["type"] == "video_url"
        ):  # the clip pass: the first clip is the surer one
            seen.append(1)
            step = {
                "type": "choice",
                "choice": "chat",
                "confidence": 0.9 if len(seen) == 1 else 0.8,
            }
            return {"answers": {"step": step, "legible": {"type": "noul", "noul": 0.9}, "live_ui": {"type": "noul", "noul": 0.9}}}  # fmt: skip
        size = (
            len(part["image_url"]["url"]) / 1e6
        )  # the frame pass: the more detailed the JPEG, the more legible
        return {"answers": {"step": {"type": "choice", "choice": "chat", "confidence": 0.9}, "legible": {"type": "noul", "noul": min(0.99, size * 20)}, "live_ui": {"type": "noul", "noul": 0.9}}}  # fmt: skip

    params = {
        "bank": str(bank),
        "transport": transport,
        "cache_dir": str(tmp_path / "cache"),
        "concurrency": 1,
        "retries": 0,
    }
    got = decide(tmp_path, clips, None, out="clips", **{**params, "send": True})
    assert len(got) == 2
    picks = moments.pick(got, "step", top=1, min_gap=0)
    assert [p["id"] for p in picks] == ["c1"] and picks[0]["kind"] == "video_clip"
    assert (picks[0]["start_s"], picks[0]["end_s"], picks[0]["t_seconds"]) == (
        0.0,
        30.0,
        None,
    )
    assert "clip bounds" in picks[0]["time"]
    work = tmp_path / "work"
    assert (
        funnel.refine(picks, work, params, every=5) is None
    )  # no send=true: the frame pass only prints its plan
    assert not list((work / "moments").glob("*.jsonl"))
    (row,) = funnel.refine(picks, work, {**params, "send": True}, every=5)
    frames = runner.read_records(work / "frames", Screen)
    assert [s.t_seconds for s in frames] == [
        0,
        5,
        10,
        15,
        20,
        25,
    ]  # inside the clip only
    judged = {m.id: m for m in runner.read_records(work / "moments", Moment)}
    best = min(
        judged.values(),
        key=lambda m: (-m.answers["legible"].value * m.answers["live_ui"].value, m.id),
    )
    assert (row["clip_id"], row["id"], row["t_seconds"]) == (
        "c1",
        best.id,
        best.t_seconds,
    )
    assert (row["clip_start_s"], row["clip_end_s"]) == (0.0, 30.0) and row[
        "clip_answers"
    ]["step"]["value"] == "chat"
    assert (
        row["link"] == f"{AAA}&t={int(best.t_seconds)}s"
        and "frame time, from the second pass" in row["time"]
    )
    assert row["score"] == pytest.approx(best.answers["legible"].value * 0.9)
    with pytest.raises(ValueError, match=r"no judged frame answered \['nope'\]"):
        funnel.refine(
            picks, work, {**params, "send": True}, every=5, rank=("legible", "nope")
        )
