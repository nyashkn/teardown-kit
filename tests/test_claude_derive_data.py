import json

import pytest

from teardown_kit import registry, runner
from teardown_kit.contracts import Claim, DataInput, DataSource, LineageEdge
from teardown_kit.gates import lineage_grounded
from teardown_kit.providers import claude_derive_data as cd


def claim(i, quote, url="https://x.com/p", segment=None, ins=(), outs=()):
    return Claim(
        id=i,
        subject="X",
        open_code="code " + i,
        quote=quote,
        source_url=url,
        source_file="f.md",
        segment=segment,
        data_inputs=[DataInput(name=n, origin=o) for n, o in ins],
        client_outputs=list(outs),
    )


CLAIMS = [
    claim(
        "c1",
        "We ingest HM Land Registry price paid data.",
        ins=[("Land Registry price paid", "public_record")],
    ),
    claim(
        "c2",
        "Our proprietary Dubai Land Department feed.",
        ins=[("DLD", "proprietary")],
    ),
    claim(
        "c3",
        "Valuation reports for lenders from comparable sales.",
        segment="lenders",
        outs=["valuation report"],
    ),
    claim(
        "c1dup",
        "we ingest HM Land Registry price paid data",
        url="https://x.com/llms-full.txt",
    ),
    claim(
        "c4", "We are headquartered in London."
    ),  # no data signal: never reaches the model
]
MAP = [
    {
        "name": "HM Land Registry",
        "vendor_tag": None,
        "origin": "public_record",
        "kind": "transaction_registry",
        "geography": ["UK"],
        "named": True,
        "claim_ids": ["c1"],
    },
    {
        "name": "DLD",
        "vendor_tag": "proprietary",
        "origin": "bogus",
        "kind": "nonsense",
        "geography": ["UAE"],
        "named": True,
        "claim_ids": ["c2", "ghost"],
    },
    {
        "name": "Dubai Land Department",
        "origin": "public_record",
        "kind": "transaction_registry",
        "named": True,
        "claim_ids": ["c2"],
    },
    {
        "name": "Transaction comparables (unnamed)",
        "origin": "unknown",
        "kind": "transaction_registry",
        "named": False,
        "claim_ids": ["c3"],
    },
    {
        "name": "Invented Corp",
        "origin": "licensed",
        "named": True,
        "claim_ids": ["ghost"],
    },  # no real claim: dropped
]
MERGE = [
    {
        "name": "Dubai Land Department",
        "origin": "public_record",
        "vendor_tag": "proprietary",
        "kind": "transaction_registry",
        "members": [1, 2],
    }
]
FEATURES = [{"feature": "AI valuation", "members": [0, 1]}]


def stub(tmp_path, replies):
    """A fake 'claude': picks its reply by the 'TASK: x' marker in the prompt."""
    s = tmp_path / "claude"
    body = "".join(
        f'grep -q "TASK: {k}" <<<"$p" && {{ echo {json.dumps(json.dumps({"is_error": False, "result": json.dumps(v)}))}; exit 0; }}\n'
        for k, v in replies.items()
    )
    s.write_text(f'#!/bin/bash\np=$(cat)\n{body}echo "no reply for task" >&2; exit 2\n')
    s.chmod(0o755)
    return str(s)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(cd, "_sleep", lambda s: None)


def sources(tmp_path):
    b = stub(tmp_path, {"data_sources_map": MAP, "data_sources_merge": MERGE})
    return cd.claude_data_sources(CLAIMS, {"bin": b, "subject": "X", "retries": 0})


def test_dedupe_prefers_page_over_llms_full_and_candidates_skip_noise():
    assert [c.id for c in cd.dedupe(CLAIMS)] == ["c1", "c2", "c3", "c4"]
    assert [c.id for c in cd.candidates(CLAIMS)] == ["c1", "c2", "c3"]


def test_sources_merged_graded_and_grounded(tmp_path):
    ss = {s.name: s for s in sources(tmp_path)}
    dld = ss["Dubai Land Department"]
    assert (
        dld.origin == "public_record" and dld.vendor_tag == "proprietary"
    )  # tag disagrees with acquisition
    assert (
        dld.evidence_claim_ids == ["c2"] and dld.grade == "B" and "DLD" in dld.aliases
    )
    assert ss["HM Land Registry"].grade == "B"
    inferred = ss["Transaction comparables (unnamed)"]
    assert inferred.grade == "C" and inferred.evidence_claim_ids == ["c3"]
    assert "Invented Corp" not in ss
    assert lineage_grounded({c.id for c in CLAIMS}, list(ss.values()), []) == []


def test_named_source_not_found_in_vendor_words_is_downgraded(tmp_path):
    reply = [dict(MAP[0], name="CoStar", origin="licensed", claim_ids=["c1"])]
    b = stub(tmp_path, {"data_sources_map": reply, "data_sources_merge": []})
    (s,) = cd.claude_data_sources(CLAIMS, {"bin": b, "subject": "X", "retries": 0})
    assert s.name == "CoStar" and s.grade == "C"  # claims never say CoStar


def test_lineage_edges_merge_features_and_clamp_grades(tmp_path):
    ss = sources(tmp_path)
    d = tmp_path / "ds"
    d.mkdir()
    (d / "s.jsonl").write_text("".join(s.model_dump_json() + "\n" for s in ss))
    ids = {s.name: s.id for s in ss}
    lm = [
        {
            "source_id": ids["HM Land Registry"],
            "feature": "Valuation",
            "segment": "lenders",
            "client_output": "valuation report",
            "claim_ids": ["c1", "c3"],
            "grade": "B",
        },
        {
            "source_id": ids["Dubai Land Department"],
            "feature": "AI valuation",
            "segment": "nope",
            "claim_ids": ["c3"],
            "grade": "B",
        },  # B but c3 is not evidence of the source
        {
            "source_id": ids["Transaction comparables (unnamed)"],
            "feature": "AI valuation",
            "claim_ids": ["c3"],
            "grade": "B",
        },  # B but source is C
        {"source_id": "ds-ghost", "feature": "x", "claim_ids": ["c1"]},
        {
            "source_id": ids["HM Land Registry"],
            "feature": "Valuation",
            "claim_ids": ["ghost"],
        },
    ]
    b = stub(tmp_path, {"lineage_map": lm, "lineage_features": FEATURES})
    es = cd.claude_lineage(
        CLAIMS,
        {
            "bin": b,
            "subject": "X",
            "retries": 0,
            "data_sources": str(d),
            "segments": "lenders,developers",
        },
    )
    got = {(e.source_id, e.feature, e.segment): e for e in es}
    assert len(es) == 3 and all(e.feature == "AI valuation" for e in es)
    land = got[(ids["HM Land Registry"], "AI valuation", "lenders")]
    assert (
        land.grade == "B"
        and land.client_output == "valuation report"
        and land.claim_ids == ["c1", "c3"]
    )
    assert (
        got[(ids["Dubai Land Department"], "AI valuation", "lenders")].grade == "C"
    )  # bad segment -> claim's segment; grade clamped
    assert (
        got[(ids["Transaction comparables (unnamed)"], "AI valuation", "lenders")].grade
        == "C"
    )
    assert lineage_grounded({c.id for c in CLAIMS}, ss, es) == []


def test_lineage_needs_data_sources_param_and_both_providers_registered():
    with pytest.raises(ValueError, match="data_sources"):
        cd.claude_lineage(CLAIMS, {})
    assert registry.get("derive_data", "claude_data_sources").out is DataSource
    assert registry.get("derive_data", "claude_lineage").out is LineageEdge


def test_runs_through_runner(tmp_path):
    i = tmp_path / "in"
    i.mkdir()
    (i / "c.jsonl").write_text("".join(c.model_dump_json() + "\n" for c in CLAIMS))
    b = stub(tmp_path, {"data_sources_map": MAP, "data_sources_merge": MERGE})
    (m,) = runner.run_stage(
        "derive_data",
        "claude_data_sources",
        i,
        tmp_path / "o",
        params={"bin": b, "subject": "X", "retries": 0},
    )
    assert m.status == "ok" and m.n_out == 3
