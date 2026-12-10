import json

import pytest

from teardown_kit import runner
from teardown_kit.contracts import MODELS, Moment, Screen
from teardown_kit.providers import decide_moments as dm
from teardown_kit.providers.parallel_decisions import HttpError
from teardown_kit.registry import DryRun

BANK = """
context: A small product with a join page and a chat.
questions:
  - id: step
    type: choice
    text: Which step is shown?
    options: {join: The join page, chat: The chat}
  - id: legible
    type: noul
    text: The text is legible.
    options: {true: Readable, false: Not readable}
  - id: depth
    type: score
    text: How deep is the screen?
    options: [shallow, deep]
"""


def choice(key, conf):
    return {
        "type": "choice",
        "choice": key,
        "confidence": conf,
        "probabilities": {key: conf},
    }


def noul(p):
    return {"type": "noul", "noul": p}


def score(x, conf):
    return {"type": "score", "score": x, "confidence": conf}


SURE = {"step": choice("chat", 0.9), "legible": noul(0.95), "depth": score(1.2, 0.8)}


class Fake:
    """A decisions endpoint: answers each question the request names, per model; records every request."""

    def __init__(self, by_model, cost=0.0002):
        self.by_model, self.cost, self.calls = by_model, cost, []

    def __call__(self, url, headers, body, timeout):
        self.calls.append(body)
        a = self.by_model[body["model"]]
        return {
            "answers": {k: a[k] for k in body["questions"] if k in a},
            "usage": {"input_tokens": 100, "output_tokens": 0, "cost": self.cost},
        }


def frame(tmp_path, name, t=0.0, video="https://www.youtube.com/watch?v=AAA", **kw):
    f = tmp_path / f"{name}.jpg"
    f.write_bytes(b"\xff\xd8fake" + name.encode())
    return Screen(
        id=name, url=f"{video}&t={int(t)}s", file=str(f), kind="video_frame",
        sha256=name, source_video=video, t_seconds=t, **kw,
    )  # fmt: skip


def bank_file(tmp_path, text=BANK):
    f = tmp_path / "bank.yml"
    f.write_text(text)
    return str(f)


def run(tmp_path, recs, fake, *, force=False, out="out", **params):
    d = tmp_path / f"in-{out}"
    d.mkdir(exist_ok=True)
    (d / "s.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in recs))
    ms = runner.run_stage(
        "moments", "decide_moments", d, tmp_path / out, force=force,
        params={"bank": bank_file(tmp_path), "transport": fake, "concurrency": 1, "retries": 0, "cache_dir": str(tmp_path / "cache"), "send": True, **params},
    )  # fmt: skip
    assert all(m.status != "failed" for m in ms), [m.error for m in ms]
    return runner.read_records(tmp_path / out, Moment)


def test_moment_is_a_contract_model():
    assert MODELS["Moment"] is Moment


def test_one_request_per_frame_carries_every_bank_question(tmp_path):
    fake = Fake({"google/gemini-decision-1": SURE})
    sources = tmp_path / "sources.jsonl"
    sources.write_text(
        json.dumps(
            {"url": "https://www.youtube.com/watch?v=AAA", "origin": "third_party"}
        )
        + "\n"
    )
    gap = Screen(id="g", url="u", file="", kind="web_page", sha256="", gap="blocked")
    got = run(
        tmp_path, [frame(tmp_path, "a"), frame(tmp_path, "b", t=30), gap], fake,
        origins=str(sources), subject="Acme", domain="a test product",
    )  # fmt: skip
    assert len(fake.calls) == 2  # a gap record is not sent
    body = fake.calls[0]
    assert list(body["questions"]) == ["step", "legible", "depth"]
    assert body["questions"]["step"] == {
        "type": "choice",
        "instructions": "Which step is shown?",
        "criteria": {"join": "The join page", "chat": "The chat"},
    }
    assert body["questions"]["legible"]["criteria"] == {
        "true": "Readable",
        "false": "Not readable",
    }  # YAML reads bare true/false keys as booleans
    assert body["questions"]["depth"]["criteria"] == ["shallow", "deep"]
    text, image = body["state"]
    assert "Acme, a test product" in text and "A small product with a join page" in text
    assert image["image_url"]["detail"] == "high"
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")
    by = {m.id: m for m in got}
    a = by["a"]
    assert a.answers["step"].model_dump() == {
        "value": "chat",
        "confidence": 0.9,
        "model": "google/gemini-decision-1",
    }
    assert (a.answers["legible"].value, a.answers["depth"].value) == (0.95, 1.2)
    assert a.flags == [] and a.origin == "third_party" and a.t_seconds == 0.0
    assert by["g"].gap == "blocked" and by["g"].answers == {}
    assert len({m.bank_sha for m in got}) == 1


def test_cap_stops_sending_says_so_and_a_rerun_resumes_from_the_cache(tmp_path, capsys):
    fake = Fake({"google/gemini-decision-1": SURE})
    recs = [frame(tmp_path, f"f{i}", t=i * 30) for i in range(5)]
    cache = str(tmp_path / "cache")
    got = run(tmp_path, recs, fake, cap=2, cache_dir=cache)
    assert len(fake.calls) == 2
    assert [bool(m.answers) for m in got] == [True, True, False, False, False]
    assert all(m.flags == ["not_sent:cap"] for m in got[2:])
    err = capsys.readouterr().err
    assert "STOPPED SENDING at cap=2: 3 items not sent" in err
    got = run(
        tmp_path, recs, fake, cache_dir=cache
    )  # no cap: only the frames not yet answered go out
    assert len(fake.calls) == 5
    assert all(m.answers and not m.flags for m in got)


def test_cap_usd_stops_once_reported_spend_reaches_it(tmp_path):
    fake = Fake({"google/gemini-decision-1": SURE}, cost=0.01)
    recs = [frame(tmp_path, f"f{i}", t=i * 30) for i in range(4)]
    got = run(tmp_path, recs, fake, cap_usd=0.02)
    assert len(fake.calls) == 2
    assert [m.flags for m in got] == [
        [],
        [],
        ["not_sent:cap_usd"],
        ["not_sent:cap_usd"],
    ]


def test_refusal_and_missing_answers_are_flagged_not_guessed(tmp_path):
    fake = Fake(
        {
            "google/gemini-decision-1": {
                "step": {"type": "refusal"},
                "depth": score(0.4, 0.9),
                # legible is absent from the response
            }
        }
    )
    (m,) = run(tmp_path, [frame(tmp_path, "a")], fake)
    assert set(m.answers) == {"depth"}
    assert m.flags == ["refusal:step", "missing:legible"]


def test_escalation_replaces_only_uncertain_answers(tmp_path):
    small = {
        "step": choice("join", 0.4),  # confidence under 0.5: uncertain
        "legible": noul(0.5),  # inside 0.3 to 0.7: uncertain
        "depth": score(1.0, 0.9),  # sure: stays
    }
    big = {
        "step": choice("chat", 0.95),
        "legible": noul(0.9),
        "depth": score(0.0, 0.99),  # must never be asked
    }
    fake = Fake({"google/gemini-decision-1": small, "big": big})
    (m,) = run(tmp_path, [frame(tmp_path, "a")], fake, escalate_to="big")
    assert [c["model"] for c in fake.calls] == ["google/gemini-decision-1", "big"]
    assert list(fake.calls[1]["questions"]) == ["step", "legible"]
    assert {q: (a.value, a.model) for q, a in m.answers.items()} == {
        "step": ("chat", "big"),
        "legible": (0.9, "big"),
        "depth": (1.0, "google/gemini-decision-1"),
    }
    assert m.flags == []


def test_escalation_refusal_keeps_the_first_answer_and_is_not_asked_twice(tmp_path):
    small = {
        "step": choice("join", 0.4),
        "legible": noul(0.5),
        "depth": score(1.0, 0.9),
    }
    big = {"step": {"type": "refusal"}, "legible": noul(0.55)}  # still uncertain
    fake = Fake({"google/gemini-decision-1": small, "big": big})
    kw = {"escalate_to": "big", "cache_dir": str(tmp_path / "cache")}
    (m,) = run(tmp_path, [frame(tmp_path, "a")], fake, **kw)
    assert m.answers["step"].model == "google/gemini-decision-1"
    assert m.answers["legible"].model == "big"
    assert m.flags == ["escalation_refusal:step", "uncertain:step", "uncertain:legible"]
    n = len(fake.calls)
    (m2,) = run(tmp_path, [frame(tmp_path, "a")], fake, out="again", **kw)
    assert (
        len(fake.calls) == n and m2.flags == m.flags
    )  # asked once, not on every rerun


def test_answered_frames_are_not_asked_again_unless_forced_or_the_bank_changes(
    tmp_path,
):
    fake = Fake({"google/gemini-decision-1": SURE})
    recs = [frame(tmp_path, "a"), frame(tmp_path, "b", t=30)]
    kw = {
        "bank": bank_file(tmp_path),
        "transport": fake,
        "cache_dir": str(tmp_path / "c"),
        "send": True,
    }
    dm.decide_moments(recs, kw)
    assert len(fake.calls) == 2
    dm.decide_moments(recs, kw)
    assert len(fake.calls) == 2  # same frames, same bank: nothing sent
    dm.decide_moments(recs, {**kw, "force": True})
    assert len(fake.calls) == 4  # forced: asked again
    changed = tmp_path / "bank2.yml"
    changed.write_text(BANK.replace("Which step is shown?", "Which step does it show?"))
    dm.decide_moments(recs, {**kw, "bank": str(changed)})
    assert len(fake.calls) == 6  # another bank hash: asked again
    recs[0] = recs[0].model_copy(update={"sha256": "other image"})
    dm.decide_moments(recs, kw)
    assert len(fake.calls) == 7  # same id but a different image: asked again


def test_runner_force_reaches_the_provider(tmp_path):
    fake = Fake({"google/gemini-decision-1": SURE})
    recs = [frame(tmp_path, "a")]
    cache = {"cache_dir": str(tmp_path / "c")}
    run(tmp_path, recs, fake, **cache)
    assert len(fake.calls) == 1
    run(tmp_path, recs, fake, **cache)
    assert len(fake.calls) == 1  # the shard manifest matches: skipped
    run(tmp_path, recs, fake, force=True, **cache)
    assert len(fake.calls) == 2  # --force: the cache is ignored too


def test_dry_run_sends_nothing_and_prints_the_plan(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    def never(*a):
        raise AssertionError("a dry run must not send")

    recs = [
        frame(tmp_path, "a"),
        frame(tmp_path, "b", t=30),
        Screen(id="x", url="u", file=str(tmp_path / "gone.jpg"), kind="web_page", sha256="x"),
    ]  # fmt: skip
    d, out_dir = tmp_path / "in-dry", tmp_path / "out-dry"
    d.mkdir()
    out_dir.mkdir()
    (d / "s.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in recs))
    (out_dir / "all.jsonl").write_text("an earlier real result\n")
    ms = runner.run_stage(
        "moments", "decide_moments", d, out_dir,
        params={"bank": bank_file(tmp_path), "transport": never, "dry_run": "true", "cap": "1", "escalate_to": "big"},
    )  # fmt: skip
    assert [m.status for m in ms] == ["skipped"]
    assert [p.name for p in out_dir.iterdir()] == ["all.jsonl"]  # no manifest written
    assert (
        out_dir / "all.jsonl"
    ).read_text() == "an earlier real result\n"  # nothing deleted
    out = capsys.readouterr().out
    assert "PLAN ONLY" in out and "2 to send" in out and "1 no_image" in out
    assert (
        "1 first pass (cap 1: 1 items would not be sent), up to 1 more for escalation"
        in out
    )
    assert "min " in out and "mean " in out and "max " in out
    assert "re-ask ONLY the uncertain answers with big, once" in out
    assert "noul in [0.3, 0.7]" in out and "confidence below 0.5" in out
    plain = {
        "bank": bank_file(tmp_path),
        "transport": never,
    }  # no send=true: still only a plan
    with pytest.raises(DryRun):
        dm.decide_moments(recs, plain)
    assert "add --param send=true to send" in capsys.readouterr().out
    with pytest.raises(DryRun):
        dm.decide_moments(
            recs, {**plain, "send": True, "dry_run": "true"}
        )  # dry_run wins over send
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        dm.decide_moments(
            recs, {"bank": bank_file(tmp_path), "send": True}
        )  # sending needs the key
    with pytest.raises(RuntimeError, match="cache_dir is required"):
        dm.decide_moments(recs, {**plain, "send": True})


def failing(*errors):
    """A transport that raises the given errors in turn, then answers SURE."""
    todo = list(errors)

    def transport(url, headers, body, timeout):
        if todo and (e := todo.pop(0)):
            raise e
        return {"answers": SURE}

    return transport


def test_a_rejected_image_and_a_busy_server_are_flagged_per_frame(tmp_path):
    def pair(tag):  # fresh frame ids, so the cache of one case never answers another
        return [frame(tmp_path, f"a{tag}"), frame(tmp_path, f"b{tag}", t=30)]

    got = run(tmp_path, pair(1), failing(HttpError(400, "bad image")))
    assert [m.flags for m in got] == [["rejected:400"], []] and got[1].answers
    got = run(tmp_path, pair(2), failing(HttpError(503, "busy")), out="busy")
    assert [m.flags for m in got] == [
        ["error:503"],
        [],
    ]  # not the image's fault: asked again next run
    got = run(tmp_path, pair(3), failing(OSError("reset")), out="net")
    assert [m.flags for m in got] == [["error:network"], []]
    again = run(tmp_path, pair(2), failing(), out="busy-again")
    assert [m.flags for m in again] == [[], []] and again[
        0
    ].answers  # the failed frame was asked again, then kept


def test_total_failure_and_auth_failure_stop_the_run(tmp_path):
    recs = [frame(tmp_path, f"f{i}", t=i * 30) for i in range(4)]
    kw = {
        "bank": bank_file(tmp_path),
        "concurrency": 1,
        "retries": 0,
        "cache_dir": str(tmp_path / "c"),
        "send": True,
    }
    with pytest.raises(
        RuntimeError, match="all 4 requests failed; the first: HTTP 400"
    ):
        dm.decide_moments(
            recs, {**kw, "transport": failing(*[HttpError(400, "x")] * 4)}
        )
    calls = []

    def unauthorised(url, headers, body, timeout):
        calls.append(1)
        raise HttpError(401, "no")

    with pytest.raises(HttpError):
        dm.decide_moments(recs, {**kw, "transport": unauthorised})
    assert len(calls) == 1  # auth stops the run: it does not try every frame


def test_a_missing_image_is_flagged_and_not_sent(tmp_path):
    fake = Fake({"google/gemini-decision-1": SURE})
    gone = Screen(
        id="x", url="u", file=str(tmp_path / "gone.jpg"), kind="web_page", sha256="x"
    )
    (m,) = run(tmp_path, [gone], fake)
    assert m.flags == ["no_image"] and fake.calls == []


def test_usage_is_metered_per_model(tmp_path):
    fake = Fake(
        {
            "google/gemini-decision-1": {**SURE, "step": choice("join", 0.2)},
            "big": SURE,
        },
        cost=0.001,
    )
    run(tmp_path, [frame(tmp_path, "a")], fake, escalate_to="big")
    (u,) = json.loads((tmp_path / "out" / "usage.json").read_text())
    assert u["stage"] == "moments"
    assert u["totals"]["decide_moments|google/gemini-decision-1"]["calls"] == 1
    big = u["totals"]["decide_moments|big"]
    assert (big["calls"], big["input_tokens"], big["cost_usd"]) == (1, 100, 0.001)


@pytest.mark.parametrize(
    ("text", "match"),
    [
        ("questions: []", "non-empty 'questions'"),
        ("just: text", "non-empty 'questions'"),
        ("questions: [{id: 'a b', type: noul, text: x}]", "unique, 1-64"),
        (
            "questions: [{id: a, type: noul, text: x}, {id: a, type: noul, text: y}]",
            "unique, 1-64",
        ),
        ("questions: [{id: a, type: pick, text: x}]", "type noul"),
        ("questions: [{id: a, type: noul, text: ''}]", "type noul"),
        (
            "questions: [{id: a, type: choice, text: x, options: {only: one}}]",
            r"2\+ options",
        ),
        (
            "questions: [{id: a, type: choice, text: x, options: {yes: y, no: n}}]",
            "quote yes/no",
        ),
        (
            "questions: [{id: a, type: score, text: x, options: {0: low}}]",
            "ordered level",
        ),
        (
            "questions: [{id: a, type: noul, text: x, options: {true: t}}]",
            "exactly true and false",
        ),
    ],
)
def test_a_malformed_bank_fails_before_any_request(tmp_path, text, match):
    with pytest.raises(ValueError, match=match):
        dm.load_bank(bank_file(tmp_path, text))


def test_bank_hash_follows_what_is_sent(tmp_path):
    a = dm.load_bank(bank_file(tmp_path))["sha"]
    assert a == dm.load_bank(bank_file(tmp_path))["sha"]
    assert (
        a
        != dm.load_bank(bank_file(tmp_path, BANK.replace("legible", "readable")))["sha"]
    )
    assert (
        a != dm.load_bank(bank_file(tmp_path, BANK.replace("A small", "A tiny")))["sha"]
    )  # context counts


def test_folded_yaml_descriptions_carry_no_trailing_newline(tmp_path):
    text = "questions:\n  - id: a\n    type: choice\n    text: >\n      Which one?\n    options:\n      x: >\n        Option x.\n      y: Option y.\n"
    (q,) = dm.load_bank(bank_file(tmp_path, text))["questions"]
    assert q["payload"]["instructions"] == "Which one?"
    assert q["payload"]["criteria"] == {"x": "Option x.", "y": "Option y."}
