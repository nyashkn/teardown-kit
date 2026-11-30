import json

import pytest

from teardown_kit import registry, runner
from teardown_kit.contracts import Question, Verdict
from teardown_kit.providers import parallel_decisions as pd

STATE = {"company": "Acme", "website": "https://acme.test"}


def qs(*items):
    return [
        Question(id=i, type=t, instructions=f"{i}?", options=o, state=STATE)
        for i, t, o in items
    ]


class Fake:
    """Records requests; answers by the order of keys in the request."""

    def __init__(self, answers, citations=(("https://a.test", "A"),), fail_first=0):
        self.answers, self.cites, self.calls, self.fail_first = (
            answers,
            citations,
            [],
            fail_first,
        )

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, headers, body))
        if self.fail_first:
            self.fail_first -= 1
            raise pd.HttpError(429, "slow down", retry_after=3)
        return {
            "answers": {
                k: self.answers[k] for k in body["questions"] if k in self.answers
            },
            "citations": [
                {"url": u, "title": t, "excerpts": []} for u, t in self.cites
            ],
            "usage": {"input_tokens": 1, "output_tokens": 0},
            "decision_id": "decisions_x",
        }


def run(recs, fake, **kw):
    return pd.parallel_decisions(recs, {"transport": fake, "batch": 100, **kw})


def test_maps_all_types_refusal_and_missing_to_verdicts():
    fake = Fake(
        {
            "q0": {"type": "noul", "noul": 0.9},
            "q1": {
                "type": "choice",
                "choice": "uae",
                "probabilities": {"uae": 0.7, "uk": 0.3},
            },
            "q2": {
                "type": "score",
                "score": 1.5,
                "legend": {},
                "probabilities": {},
                "confidence": 0.4,
            },
            "q3": {"type": "refusal"},
            # q4 missing entirely
        }
    )
    v = run(
        qs(
            ("a", "noul", None),
            ("b", "choice", ["uae", "uk"]),
            ("c", "score", ["lo", "hi"]),
            ("d", "noul", None),
            ("e", "noul", None),
        ),
        fake,
    )
    assert [(x.answer, x.confidence, x.refusal) for x in v] == [
        (0.9, None, False),
        ("uae", 0.7, False),
        (1.5, 0.4, False),
        (None, None, True),
        (None, None, True),
    ]
    assert all(x.citations == ["https://a.test"] for x in v)
    body = fake.calls[0][2]
    assert body["state"] == STATE and fake.calls[0][0].endswith("/v1/decisions")
    assert body["questions"]["q1"]["criteria"] == {"uae": "uae", "uk": "uk"}
    assert body["questions"]["q2"]["criteria"] == ["lo", "hi"]


def test_batches_by_state_and_chunk_size():
    other = Question(id="z", type="noul", instructions="z?", state={"company": "Other"})
    recs = [*qs(*[(f"i{n}", "noul", None) for n in range(5)]), other]
    fake = Fake({f"q{n}": {"type": "noul", "noul": 0.5} for n in range(5)})
    v = run(recs, fake, batch=2)
    assert [len(c[2]["questions"]) for c in fake.calls] == [
        2,
        2,
        1,
        1,
    ]  # 3 chunks for Acme + 1 for Other
    assert [x.question_id for x in v] == [r.id for r in recs]


def test_ids_with_odd_characters_are_not_sent_as_api_keys():
    fake = Fake({"q0": {"type": "noul", "noul": 0.1}})
    (v,) = run(
        [Question(id="has space/slash", type="noul", instructions="x", state=STATE)],
        fake,
    )
    assert v.question_id == "has space/slash" and v.answer == 0.1


def test_choice_without_options_is_rejected():
    with pytest.raises(ValueError, match="no options"):
        run(qs(("a", "choice", None)), Fake({}))


def test_retries_429_after_advertised_wait(monkeypatch):
    waits = []
    monkeypatch.setattr(pd, "_sleep", waits.append)
    fake = Fake({"q0": {"type": "noul", "noul": 0.2}}, fail_first=2)
    (v,) = run(qs(("a", "noul", None)), fake)
    assert v.answer == 0.2 and waits == [3, 3]


def test_non_retryable_error_propagates():
    def bad(*a):
        raise pd.HttpError(422, "bad request")

    with pytest.raises(pd.HttpError):
        run(qs(("a", "noul", None)), bad)


def test_missing_key_fails_loudly(monkeypatch):
    monkeypatch.delenv("PARALLEL_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="PARALLEL_API_KEY"):
        pd.parallel_decisions(qs(("a", "noul", None)), {})


def test_advanced_settings_and_raw_dir(tmp_path):
    fake = Fake({"q0": {"type": "noul", "noul": 0.2}})
    run(
        qs(("a", "noul", None)),
        fake,
        location="gb",
        include_excerpts="false",
        raw_dir=str(tmp_path),
    )
    assert fake.calls[0][2]["advanced_settings"] == {
        "location": "gb",
        "include_excerpts": False,
    }
    assert (
        json.loads((tmp_path / "call000.json").read_text())["response"]["decision_id"]
        == "decisions_x"
    )


def test_runs_through_runner_and_registry(tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    (d / "q.jsonl").write_text(qs(("a", "noul", None))[0].model_dump_json() + "\n")
    fake = Fake({"q0": {"type": "noul", "noul": 0.8}})
    (m,) = runner.run_stage(
        "judge", "parallel_decisions", d, tmp_path / "o", params={"transport": fake}
    )
    assert m.status == "ok" and m.n_out == 1
    (v,) = runner.read_records(tmp_path / "o", Verdict)
    assert v.answer == 0.8
    assert ("judge", "parallel_decisions") in {
        (p.stage, p.name) for p in registry.all_providers()
    }
