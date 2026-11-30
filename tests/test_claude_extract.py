import json

import pytest

from teardown_kit import registry, runner
from teardown_kit.contracts import Claim, SourceDoc
from teardown_kit.providers import claude_extract as ce

DOC = "# Platform\n\nWe ingest Dubai Land Department transactions daily.\n\n# Pricing\n\nPlans start at $99 per month.\n"
GOOD = {
    "open_code": "ingests Dubai transaction registry daily",
    "quote": "We ingest Dubai Land Department transactions daily.",
    "segment": "lenders",
    "grade": "A",
    "data_inputs": [
        {"name": "DLD transactions", "origin": "public_record", "freshness": "daily"},
        {"name": "x", "origin": "bogus"},
    ],
    "client_outputs": ["report"],
}
FAKE = {"open_code": "invented", "quote": "We own every title deed in the UAE."}


def stub(tmp_path, reply, fail_first=0):
    """A fake 'claude': swallows stdin, optionally fails N times, then prints a JSON envelope."""
    (tmp_path / "env.json").write_text(json.dumps({"is_error": False, "result": reply}))
    s = tmp_path / "claude"
    s.write_text(
        f"#!/bin/bash\ncat >/dev/null\necho x >> {tmp_path}/calls\n"
        f'[ $(wc -l < {tmp_path}/calls) -le {fail_first} ] && {{ echo "overloaded" >&2; exit 1; }}\n'
        f"cat {tmp_path}/env.json\n"
    )
    s.chmod(0o755)
    return str(s)


def sub(tmp_path):
    d = tmp_path / "sub"
    d.mkdir()
    return d


def run(tmp_path, reply, fail_first=0, text=DOC, **params):
    f = tmp_path / "d.md"
    f.write_text(text)
    doc = SourceDoc(
        id="d1", url="https://x.com/p", file=str(f), sha256="0", origin="third_party"
    )
    return ce.claude_extract(
        [doc], {"bin": stub(tmp_path, reply, fail_first), "subject": "X", **params}
    )


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(ce, "_sleep", lambda s: None)


def test_valid_json_maps_to_claims(tmp_path):
    (c,) = run(tmp_path, json.dumps([GOOD]))
    assert (
        c.id == "d1-01"
        and c.grade == "B"
        and c.segment is None
        or c.segment == "lenders"
    )
    assert c.source_url == "https://x.com/p" and c.client_outputs == ["report"]
    assert [(d.name, d.origin) for d in c.data_inputs] == [
        ("DLD transactions", "public_record"),
        ("x", "unknown"),
    ]


def test_fenced_and_object_wrapped_json(tmp_path):
    assert (
        len(
            run(tmp_path, "Here:\n```json\n" + json.dumps({"claims": [GOOD]}) + "\n```")
        )
        == 1
    )


def test_malformed_items_skipped_and_garbage_retried_then_fails(tmp_path):
    cs = run(
        tmp_path,
        json.dumps([GOOD, "str", {"quote": "no code"}, {"open_code": "no quote"}]),
    )
    assert len(cs) == 1
    with pytest.raises(RuntimeError, match="no JSON"):
        run(sub(tmp_path), "I cannot do that", retries=1)


def test_fabricated_quote_is_dropped_and_logged(tmp_path):
    cs = run(tmp_path, json.dumps([GOOD, FAKE]), dropped_dir=str(tmp_path / "dropped"))
    assert [c.open_code for c in cs] == [GOOD["open_code"]]
    assert "invented" in (tmp_path / "dropped" / "d1.dropped.json").read_text()


def test_whitespace_and_case_differences_still_ground(tmp_path):
    q = dict(GOOD, quote="we ingest  Dubai Land Department\ntransactions daily.")
    assert len(run(tmp_path, json.dumps([q]))) == 1


def test_transient_failure_is_retried(tmp_path):
    assert len(run(tmp_path, json.dumps([GOOD]), fail_first=2)) == 1
    with pytest.raises(RuntimeError, match="overloaded"):
        run(sub(tmp_path), json.dumps([GOOD]), fail_first=9, retries=1)


def test_chunking_is_lossless_and_respects_limit():
    big = "".join(f"# H{i}\n\n{'word ' * 400}\n\n" for i in range(10)) + "x" * 5000
    parts = ce.chunk(big, 3000)
    assert (
        "".join(parts) == big and all(len(p) <= 3000 for p in parts) and len(parts) > 5
    )


def test_big_doc_runs_per_chunk_and_ids_stay_unique(tmp_path):
    big = DOC + "".join(f"# S{i}\n\n{'filler ' * 300}\n\n" for i in range(6))
    cs = run(tmp_path, json.dumps([GOOD]), text=big, chunk_chars=2500)
    n = len((tmp_path / "calls").read_text().splitlines())
    assert n > 1 and len({c.id for c in cs}) == len(cs) == n


def test_gap_doc_yields_nothing_and_provider_registered(tmp_path):
    doc = SourceDoc(id="g", url="https://x.com/g", file="", sha256="0", gap="blocked")
    assert ce.claude_extract([doc], {"bin": "/nonexistent"}) == []
    assert registry.get("extract", "claude_extract").out is Claim


def test_runs_through_runner_one_shard_per_doc(tmp_path):
    f = tmp_path / "d.md"
    f.write_text(DOC)
    d = tmp_path / "in"
    d.mkdir()
    (d / "s.jsonl").write_text(
        SourceDoc(
            id="d1", url="https://x.com/p", file=str(f), sha256="0"
        ).model_dump_json()
        + "\n"
    )
    (m,) = runner.run_stage(
        "extract",
        "claude_extract",
        d,
        tmp_path / "o",
        shard_by="id",
        params={"bin": stub(tmp_path, json.dumps([GOOD])), "subject": "X"},
    )
    assert m.status == "ok" and m.n_out == 1
    assert runner.verify(tmp_path / "o", Claim) == 1
