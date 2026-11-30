import threading
import time

import pytest

from teardown_kit import registry, runner
from teardown_kit.contracts import Claim


def claim(i, f):
    return Claim(
        id=i, subject="s", open_code="x", quote="q", source_url="u", source_file=f
    )


@pytest.fixture
def provider():
    calls, seen = [], set()

    @registry.register("extract", "fake", inp=Claim, out=Claim, version="1")
    def fake(recs, params):
        calls.append(len(recs))
        seen.add(threading.get_ident())
        time.sleep(0.05)
        if params.get("boom") and recs[0].source_file == "bad":
            raise RuntimeError("boom")
        return [
            r.model_copy(update={"open_code": params.get("code", "y")}) for r in recs
        ]

    return calls, seen


def write_in(tmp_path, recs):
    d = tmp_path / "in"
    d.mkdir()
    (d / "a.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in recs))
    return d


def test_fanout_resume_and_force(tmp_path, provider):
    calls, seen = provider
    d = write_in(tmp_path, [claim(str(i), f"f{i % 3}") for i in range(9)])
    out = tmp_path / "out"
    ms = runner.run_stage("extract", "fake", d, out, shard_by="source_file", workers=3)
    assert sorted(m.shard for m in ms) == ["f0", "f1", "f2"] and all(
        m.status == "ok" for m in ms
    )
    assert len(seen) > 1  # shards ran on several threads
    assert runner.verify(out, Claim) == 9
    n = len(calls)
    assert {
        m.status
        for m in runner.run_stage("extract", "fake", d, out, shard_by="source_file")
    } == {"skipped"}
    assert len(calls) == n  # resume: provider not called again
    runner.run_stage(
        "extract", "fake", d, out, shard_by="source_file", params={"code": "z"}
    )
    assert len(calls) == n + 3  # changed params invalidate the manifest


def test_failed_shard_does_not_stop_others(tmp_path, provider):
    d = write_in(tmp_path, [claim("1", "bad"), claim("2", "ok")])
    ms = {
        m.shard: m
        for m in runner.run_stage(
            "extract",
            "fake",
            d,
            tmp_path / "o",
            shard_by="source_file",
            params={"boom": "1"},
        )
    }
    assert (
        ms["bad"].status == "failed"
        and "boom" in ms["bad"].error
        and ms["ok"].status == "ok"
    )


def test_unknown_provider_lists_registered(provider):
    with pytest.raises(KeyError, match="fake"):
        registry.get("extract", "nope")
