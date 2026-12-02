import json
import threading

import pytest

from teardown_kit import cli, registry, runner, usage
from teardown_kit.contracts import Claim
from teardown_kit.providers import claude_extract as ce

ENV = {
    "is_error": False,
    "result": "[]",
    "usage": {
        "input_tokens": 100,
        "output_tokens": 40,
        "cache_read_input_tokens": 900,
        "cache_creation_input_tokens": 10,
    },
    "total_cost_usd": 0.25,
    "duration_ms": 2500,
}


@pytest.fixture(autouse=True)
def clean():
    usage.reset()
    yield
    usage.reset()


def test_record_sums_per_provider_and_model_and_cost_stays_unknown_without_a_price():
    usage.record("a", "m1", input_tokens=5, cost_usd=0.5)
    usage.record("a", "m1", input_tokens=7, cost_usd=0.25)
    usage.record("a", "m2", input_tokens=1)  # no reported cost
    t = usage.drain()
    assert t["a|m1"]["calls"] == 2 and t["a|m1"]["input_tokens"] == 12
    assert t["a|m1"]["cost_usd"] == pytest.approx(0.75)
    assert t["a|m2"]["cost_usd"] is None  # unknown, never 0
    assert usage.drain() == {}  # drain clears


def test_record_claude_reads_the_envelope():
    usage.record_claude("p", "sonnet", ENV)
    t = usage.drain()["p|sonnet"]
    assert (t["input_tokens"], t["output_tokens"]) == (100, 40)
    assert (t["cache_read_tokens"], t["cache_write_tokens"]) == (900, 10)
    assert t["cost_usd"] == 0.25 and t["seconds"] == 2.5 and t["failed"] == 0
    usage.record_claude("p", "sonnet", {"is_error": True})
    assert usage.drain()["p|sonnet"]["failed"] == 1


def test_record_is_thread_safe():
    def work():
        for _ in range(500):
            usage.record("t", "m")

    ts = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert usage.drain()["t|m"]["calls"] == 4000


def test_claude_extract_records_tokens_from_the_cli_envelope(tmp_path):
    stub = tmp_path / "claude"
    env = {**ENV, "result": json.dumps([])}
    stub.write_text(f"#!/bin/bash\ncat >/dev/null\ncat {tmp_path}/env.json\n")
    (tmp_path / "env.json").write_text(json.dumps(env))
    stub.chmod(0o755)
    doc = tmp_path / "d.md"
    doc.write_text("# A\n\nsome text here.\n")
    from teardown_kit.contracts import SourceDoc

    ce.claude_extract(
        [
            SourceDoc(
                id="d", url="https://x.com", file=str(doc), sha256="0", origin="vendor"
            )
        ],
        {"bin": str(stub), "subject": "X", "model": "sonnet"},
    )
    t = usage.drain()["claude_extract|sonnet"]
    assert t["calls"] == 1 and t["input_tokens"] == 100 and t["cost_usd"] == 0.25


@pytest.fixture
def provider():
    @registry.register("extract", "metered", inp=Claim, out=Claim, version="1")
    def metered(recs, params):
        for _ in recs:
            usage.record("metered", "m", input_tokens=10, cost_usd=0.1)
        return list(recs)


def _claim(i, f):
    return Claim(
        id=i, subject="s", open_code="x", quote="q", source_url="u", source_file=f
    )


def test_run_stage_writes_usage_json_and_a_resume_adds_nothing(tmp_path, provider):
    d = tmp_path / "in"
    d.mkdir()
    (d / "a.jsonl").write_text(
        "".join(_claim(f"c{i}", f"f{i % 2}").model_dump_json() + "\n" for i in range(4))
    )
    out = tmp_path / "out"
    runner.run_stage("extract", "metered", d, out, shard_by="source_file", workers=2)
    runs = json.loads((out / "usage.json").read_text())
    assert (
        len(runs) == 1
        and runs[0]["stage"] == "extract"
        and runs[0]["provider"] == "metered@1"
    )
    assert runs[0]["totals"]["metered|m"]["calls"] == 4
    assert runs[0]["totals"]["metered|m"]["input_tokens"] == 40
    runner.run_stage(
        "extract", "metered", d, out, shard_by="source_file"
    )  # all shards skipped
    assert len(json.loads((out / "usage.json").read_text())) == 1
    assert (
        len(list(out.glob("*.jsonl"))) == 2
    )  # usage.json must not look like a record file
    rows = usage.summarize(usage.find([tmp_path]))
    assert rows[0]["calls"] == 4 and rows[0]["cost_usd"] == pytest.approx(0.4)


def test_usage_command_prints_a_table_and_fails_when_nothing_recorded(
    tmp_path, provider, capsys
):
    assert cli.main(["usage", str(tmp_path)]) == 1
    d = tmp_path / "in"
    d.mkdir()
    (d / "a.jsonl").write_text(_claim("c0", "f").model_dump_json() + "\n")
    runner.run_stage("extract", "metered", d, tmp_path / "ev" / "extract")
    assert cli.main(["usage", str(tmp_path / "ev"), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["calls"] == 1
    assert cli.main(["usage", str(tmp_path / "ev")]) == 0
    assert "TOTAL" in capsys.readouterr().out
