import json

from teardown_kit.cli import main
from teardown_kit.contracts import Moment, MomentAnswer
from teardown_kit.moments import best_frames, pick

V1, V2 = "https://www.youtube.com/watch?v=AAA", "https://www.youtube.com/watch?v=BBB"


def moment(id, step, conf, *, video=V1, t=0.0, origin="vendor", **answers):
    return Moment(
        id=id, file=f"{id}.jpg", url=f"{video}&t={int(t)}s", kind="video_frame",
        sha256=id, source_video=video, t_seconds=t, origin=origin, bank_sha="b",
        answers={
            "step": MomentAnswer(value=step, confidence=conf),
            **{q: MomentAnswer(value=v) for q, v in answers.items()},
        },
    )  # fmt: skip


def ids(rows):
    return [(r["value"], r["id"]) for r in rows]


def test_top_k_by_confidence_with_a_minimum_gap_between_picks_of_one_video():
    ms = [
        moment("a", "chat", 0.99, t=100),
        moment("b", "chat", 0.98, t=110),  # 10 s from a, same video: too close
        moment("c", "chat", 0.97, t=120),  # exactly 20 s from a: allowed
        moment("d", "chat", 0.96, video=V2, t=105),  # another video: no gap rule
        moment("e", "chat", 0.95, t=500),  # would be a 4th pick
        moment("f", "join", 0.60, t=0),
    ]
    rows = pick(ms, "step", top=3)
    assert ids(rows) == [("chat", "a"), ("chat", "c"), ("chat", "d"), ("join", "f")]
    assert [r["rank"] for r in rows] == [1, 2, 3, 1]
    assert [r["id"] for r in pick(ms, "step", top=3, min_gap=0)][:3] == ["a", "b", "c"]
    r = rows[0]
    assert (
        r["file"],
        r["source_video"],
        r["t_seconds"],
        r["origin"],
        r["confidence"],
    ) == ("a.jpg", V1, 100.0, "vendor", 0.99)
    assert r["link"] == f"{V1}&t=100s" and r["answers"]["step"]["value"] == "chat"


def test_per_origin_quota_lets_third_party_frames_appear():
    ms = [moment(f"v{i}", "chat", 0.99 - i / 100, t=i * 60) for i in range(5)]
    ms.append(moment("t1", "chat", 0.5, video=V2, origin="third_party"))
    assert ids(pick(ms, "step", top=3)) == [
        ("chat", "v0"),
        ("chat", "v1"),
        ("chat", "v2"),
    ]
    rows = pick(ms, "step", top=3, per_origin=2)
    assert ids(rows) == [("chat", "v0"), ("chat", "v1"), ("chat", "t1")]
    assert {r["origin"] for r in rows} == {"vendor", "third_party"}


def test_ties_break_by_id_and_the_result_does_not_depend_on_input_order():
    ms = [moment(i, "chat", 0.8, t=n * 60) for n, i in enumerate("cabd")]
    assert [r["id"] for r in pick(ms, "step", top=2)] == ["a", "b"]
    assert pick(ms, "step", top=2) == pick(ms[::-1], "step", top=2)


def test_minimums_gaps_and_missing_answers_are_skipped():
    ms = [
        moment("live", "chat", 0.9, live_ui=0.95, legible=0.9),
        moment(
            "slide", "chat", 0.99, t=60, live_ui=0.1, legible=0.9
        ),  # best step, but a slide
        moment("blurry", "chat", 0.8, t=120, live_ui=0.9, legible=0.2),
        moment(
            "unasked", "chat", 0.7, t=180
        ),  # no live_ui answer: cannot meet a minimum
    ]
    rows = pick(ms, "step", minimums={"live_ui": 0.7, "legible": 0.5})
    assert [r["id"] for r in rows] == ["live"]
    gap = Moment(
        id="g",
        file="",
        url="u",
        kind="web_page",
        sha256="",
        bank_sha="b",
        gap="blocked",
    )
    refused = ms[0].model_copy(
        update={"id": "r", "answers": {}, "flags": ["refusal:step"]}
    )
    assert [r["id"] for r in pick([*ms, gap, refused], "step", top=9)] == [
        "slide",
        "live",
        "blurry",
        "unasked",
    ]


def test_a_page_image_links_to_its_page():
    page = Moment(
        id="p", file="p.jpg", url="https://x.test/page", kind="web_page", sha256="p", bank_sha="b",
        answers={"step": MomentAnswer(value="chat", confidence=0.9)},
    )  # fmt: skip
    (row,) = pick([page, page.model_copy(update={"id": "q"})], "step")[:1]
    assert row["link"] == "https://x.test/page" and row["source_video"] is None


def test_cli_pick_reads_a_moments_dir_and_writes_jsonl(tmp_path, capsys):
    d = tmp_path / "m"
    d.mkdir()
    ms = [
        moment("a", "chat", 0.9, live_ui=0.9),
        moment("b", "join", 0.8, t=50, live_ui=0.3),
    ]
    (d / "all.jsonl").write_text("".join(m.model_dump_json() + "\n" for m in ms))
    out = tmp_path / "picks.jsonl"
    assert (
        main(
            [
                "moments",
                "pick",
                "--in",
                str(d),
                "--by",
                "step",
                "--min",
                "live_ui=0.5",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    assert [json.loads(ln)["id"] for ln in out.read_text().splitlines()] == ["a"]
    assert "1 picks over 1 values" in capsys.readouterr().err
    assert (
        main(["moments", "pick", "--in", str(d), "--by", "stpe"]) == 1
    )  # a typo says what was answered
    assert "answered: ['live_ui', 'step']" in capsys.readouterr().err


def clip(
    id,
    step,
    conf,
    start,
    end,
    *,
    video=V1,
    origin="vendor",
    kind="video_clip",
    file=None,
):
    return Moment(
        id=id, file=f"{id}.mp4" if file is None else file, url=f"{video}&t={int(start)}s", kind=kind,
        sha256=id, source_video=video, start_s=start, end_s=end, origin=origin, bank_sha="b",
        answers={"step": MomentAnswer(value=step, confidence=conf)},
    )  # fmt: skip


def test_clips_are_apart_by_the_distance_between_their_spans_and_link_to_their_start():
    ms = [
        clip("a", "chat", 0.99, 0, 30),
        clip("b", "chat", 0.98, 25, 55),  # overlaps a: 0 s apart
        clip("c", "chat", 0.97, 40, 70),  # starts 10 s after a ends: too close
        clip("d", "chat", 0.96, 50, 80),  # exactly 20 s after a ends: allowed
        clip("e", "chat", 0.95, 0, 30, video=V2),  # another video: no gap rule
    ]
    rows = pick(ms, "step", top=4)
    assert [r["id"] for r in rows] == ["a", "d", "e"]
    a, d, _ = rows
    assert (a["kind"], a["start_s"], a["end_s"], a["t_seconds"]) == (
        "video_clip",
        0,
        30,
        None,
    )
    assert (a["link"], d["link"]) == (f"{V1}&t=0s", f"{V1}&t=50s")
    assert "clip bounds" in a["time"] and "per clip" in a["time"]
    assert [r["id"] for r in pick(ms, "step", top=4, min_gap=0)] == ["a", "b", "c", "d"]


def test_a_whole_video_has_no_moment_in_it_and_covers_its_clips():
    whole = clip("w", "chat", 0.9, 0.0, 600.0, kind="video_whole", file="")
    inside = clip("c", "chat", 0.8, 100, 130)
    rows = pick([inside, whole], "step", top=2)
    assert [r["id"] for r in rows] == ["w"]  # 0 s apart from any clip of its own video
    assert rows[0]["kind"] == "video_whole" and "per video" in rows[0]["time"]
    assert [
        r["id"]
        for r in pick(
            [inside, whole.model_copy(update={"source_video": V2})], "step", top=2
        )
    ] == ["w", "c"]


def judged(id, t, legible, live_ui, *, video=V1, conf=0.9, only=None, step=None):
    answers = {
        "legible": legible,
        "live_ui": live_ui,
        **({"step": step} if step else {}),
    }
    return Moment(
        id=id, file=f"{id}.jpg", url=f"{video}&t={int(t)}s", kind="video_frame", sha256=id,
        source_video=video, t_seconds=t, bank_sha="b",
        answers={q: MomentAnswer(value=v, confidence=conf) for q, v in answers.items() if only in (None, q)},
    )  # fmt: skip


def test_the_best_frame_of_a_clip_is_the_most_legible_live_one_inside_it():
    picks = pick([clip("a", "chat", 0.9, 0, 30), clip("d", "chat", 0.8, 100, 130), clip("z", "chat", 0.7, 300, 330)], "step", top=3)  # fmt: skip
    frames = [
        judged("f1", 5, 0.9, 0.9),  # 0.81
        judged("f2", 10, 0.99, 0.9),  # 0.891
        judged("f6", 20, 0.9, 0.99, conf=0.95),  # the same product, surer: beats f2
        judged(
            "f0", 25, 0.99, 0.9, conf=0.95, step="join"
        ),  # the same product and confidence: the lower id wins
        judged(
            "only-legible", 3, 1.0, 1.0, only="legible"
        ),  # no live_ui answer: cannot be ranked
        judged("late", 31, 1.0, 1.0),  # after the clip
        judged("other", 12, 1.0, 1.0, video=V2),  # another video
        judged("f5", 110, 0.5, 0.5),
        judged("gap", 1, 1.0, 1.0).model_copy(
            update={"gap": "blocked"}
        ),  # a gap record is never a frame
    ]
    a, d, z = best_frames(picks, frames)
    assert (a["clip_id"], a["id"], a["t_seconds"], a["link"]) == (
        "a",
        "f0",
        25.0,
        f"{V1}&t=25s",
    )
    assert (
        a["score"] == 0.99 * 0.9
        and a["file"] == "f0.jpg"
        and a["answers"]["legible"]["value"] == 0.99
    )
    assert (
        a["clip_start_s"],
        a["clip_end_s"],
        a["clip_file"],
        a["value"],
        a["rank"],
    ) == (0, 30, "a.mp4", "chat", 1)
    assert (
        a["clip_answers"]["step"]["confidence"] == 0.9
        and "frame time, from the second pass" in a["time"]
    )
    assert (d["id"], d["t_seconds"], d["flags"]) == ("f5", 110.0, [])
    assert a["flags"] == [
        "differs:step=join"
    ]  # the frame says another step than its clip: kept, and flagged
    assert (z["id"], z["file"], z["score"], z["flags"]) == (
        None,
        None,
        None,
        ["no_frame"],
    )  # the gap shows
    assert z["link"] == f"{V1}&t=300s" and "link is the clip start" in z["time"]
    assert best_frames(picks, frames[::-1]) == best_frames(
        picks, frames
    )  # not input order


def clips_dir(tmp_path, *moments):
    d = tmp_path / "m"
    d.mkdir()
    (d / "all.jsonl").write_text("".join(m.model_dump_json() + "\n" for m in moments))
    return d


def test_cli_pick_frames_prints_the_plan_and_writes_nothing_without_send(
    tmp_path, capsys
):
    d = clips_dir(
        tmp_path, clip("a", "chat", 0.9, 0, 30, file=str(tmp_path / "gone.mp4"))
    )
    bank = tmp_path / "bank.yml"
    bank.write_text(
        'questions:\n  - {id: legible, type: noul, text: "Legible?", options: {true: "Yes", false: "No"}}\n'
    )
    out = tmp_path / "best.jsonl"
    args = ["moments", "pick", "--in", str(d), "--by", "step", "--frames", "--out", str(out), "--param", f"bank={bank}", "--param", f"cache_dir={tmp_path / 'c'}"]  # fmt: skip
    assert main(args) == 0
    seen = capsys.readouterr()
    assert (
        "PLAN ONLY" in seen.out
        and "frame pass not sent" in seen.err
        and not out.exists()
    )


def test_cli_pick_frames_refuses_a_whole_video_pick(tmp_path, capsys):
    d = clips_dir(
        tmp_path, clip("w", "chat", 0.9, 0.0, 600.0, kind="video_whole", file="")
    )
    assert main(["moments", "pick", "--in", str(d), "--by", "step", "--frames"]) == 1
    assert (
        "frames need clips cut to a local mp4; 1 picks are not"
        in capsys.readouterr().err
    )
