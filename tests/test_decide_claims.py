import json
from pathlib import Path

import yaml

from teardown_kit import runner
from teardown_kit.contracts import Block, Claim, ClaimReview
from teardown_kit.providers import decide_claims as dc


def setup(
    tmp_path,
    quote="It makes things",
    page="Welcome.\nThe product IT MAKES THINGS for you.\n",
):
    (tmp_path / "subject.yml").write_text(
        yaml.safe_dump(
            {
                "subject": "Acme",
                "description": "a workflow tool",
                "axis": "the step at which a capability acts",
            }
        )
    )
    (tmp_path / "page.md").write_text(page)
    blocks = tmp_path / "blocks"
    blocks.mkdir()
    (blocks / "all.jsonl").write_text(
        Block(id="b1", name="Doing the work", position="1").model_dump_json() + "\n"
    )
    (blocks / "axis.json").write_text(
        json.dumps(
            {
                "axis": "the step at which a capability acts",
                "blocks": [
                    {
                        "id": "b1",
                        "name": "Doing the work",
                        "position": "1",
                        "definition": "the main job",
                    }
                ],
            }
        )
    )
    lenses = tmp_path / "lenses"
    lenses.mkdir()
    (lenses / "learning-design.yml").write_text(
        yaml.safe_dump(
            {
                "lens": "learning-design",
                "title": "Learning design",
                "terms": [
                    {
                        "id": "t1",
                        "name": "Task-level feedback",
                        "definition": "x",
                        "ui_signature": "a",
                    }
                ],
            }
        )
    )
    claims = tmp_path / "claims"
    claims.mkdir()
    (claims / "all.jsonl").write_text(
        Claim(
            id="c1",
            subject="Acme",
            open_code="it makes things",
            quote=quote,
            source_url="https://acme.test",
            source_file="page.md",
        ).model_dump_json()
        + "\n"
    )
    return claims


def params(tmp_path, **kw):
    return {
        "subject_file": str(tmp_path / "subject.yml"),
        "blocks": str(tmp_path / "blocks"),
        "lenses": str(tmp_path / "lenses"),
        "claims": str(tmp_path / "claims"),
        "root": str(tmp_path),
        "cache_dir": str(tmp_path / "cache"),
        "send": "true",
        "cap_usd": "0.01",
        "workers": "1",
        **kw,
    }


def fake(choice_for, calls, conf=0.9):
    """A transport that answers q1..qn from `choice_for(question index)`; counts calls."""

    def transport(url, headers, body, timeout):
        calls.append(body)
        qs = list(body["questions"].values())
        answers = {}
        for i, q in enumerate(body["questions"], 1):
            crit = list(qs[i - 1]["criteria"])
            pick = choice_for(i - 1, crit)
            answers[q] = {
                "type": "choice",
                "choice": pick,
                "probabilities": {
                    k: (conf if k == pick else (1 - conf) / max(1, len(crit) - 1))
                    for k in crit
                },
            }
        return {"answers": answers, "usage": {"cost": 0.0001, "input_tokens": 100}}

    return transport


def run(tmp_path, name, **kw):
    claims = Path(kw.pop("in_dir", tmp_path / "claims"))
    force = str(kw.pop("force", "false")).lower() == "true"
    return runner.run_stage(
        "judge_claims",
        "decide_claims",
        claims,
        tmp_path / name,
        params=params(tmp_path, **kw),
        force=force,
    )


def answers(i, crit):
    return "b1" if i == 0 else "yes" if i == 1 else "t1"


def test_two_judges_agree_and_the_lens_tag_is_strong(tmp_path):
    setup(tmp_path)
    calls = []
    ms = run(tmp_path, "out", transport=fake(answers, calls), judge="both")
    assert ms[0].status == "ok"
    (rev,) = runner.read_records(tmp_path / "out", ClaimReview)
    assert rev.cells["block"].status == "agree" and rev.cells["block"].value == "b1"
    assert rev.cells["supports"].value == "yes"
    assert [(t.lens, t.term, t.strong) for t in rev.lens_tags] == [
        ("learning-design", "t1", True)
    ]
    assert len(calls) == 2  # A and B


def test_a_quote_is_located_ignoring_case_and_a_missing_assignment_does_not_raise(
    tmp_path,
):
    setup(tmp_path, quote="it makes things")  # the page has IT MAKES THINGS
    calls = []
    run(tmp_path, "out", transport=fake(answers, calls), judge="a")
    seen = calls[0]["state"]
    assert "Page text before the quote" in seen and "Welcome. The product" in seen
    (rev,) = runner.read_records(tmp_path / "out", ClaimReview)
    assert rev.sonnet is None  # no assign dir: no differs_sonnet reason, no crash


def test_a_refusal_is_a_flag_not_a_value(tmp_path):
    setup(tmp_path)

    def transport(url, headers, body, timeout):
        return {"answers": {k: {"type": "refusal"} for k in body["questions"]}}

    run(tmp_path, "out", transport=transport, judge="a")
    (rev,) = runner.read_records(tmp_path / "out", ClaimReview)
    assert rev.cells["block"].status == "unanswered"
    assert any(f.startswith("refusal:") for f in rev.flags)


def test_answers_are_cached_so_a_forced_rerun_sends_nothing(tmp_path):
    setup(tmp_path)
    calls = []
    transport = fake(answers, calls)
    run(tmp_path, "out", transport=transport, judge="both")
    assert len(calls) == 2
    run(tmp_path, "out", transport=transport, judge="both", force="true")
    assert len(calls) == 2  # the cache, not the runner, is the budget


def test_escalation_asks_only_the_claims_with_a_reason(tmp_path):
    setup(tmp_path)

    def unsure(i, crit):  # A: a flat distribution on the block question
        return "b1" if i == 0 else "yes" if i == 1 else "none"

    calls_a = []
    run(tmp_path, "out", transport=fake(unsure, calls_a, conf=0.2), judge="a")
    calls_b = []
    run(
        tmp_path,
        "out",
        transport=fake(lambda i, crit: "none" if i == 0 else answers(i, crit), calls_b),
        judge="b",
        only="escalated",
    )
    assert len(calls_b) == 1
    (rev,) = runner.read_records(tmp_path / "out", ClaimReview)
    assert rev.cells["block"].status == "judges_differ"


def test_plan_only_spends_nothing(tmp_path):
    setup(tmp_path)
    calls = []
    ms = run(tmp_path, "out", transport=fake(answers, calls), send="false")
    assert ms[0].status == "skipped" and not calls
    assert not (tmp_path / "out" / "all.jsonl").exists()


def test_send_needs_a_cap(tmp_path):
    setup(tmp_path)
    p = params(tmp_path, transport=fake(answers, []))
    p.pop("cap_usd")
    try:
        dc.decide_claims(runner.read_records(Path(p["claims"]), Claim), p)
    except ValueError as e:
        assert "cap_usd" in str(e)
    else:
        raise AssertionError("an uncapped paid run must be refused")
