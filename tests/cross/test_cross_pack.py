"""The pack: out/*.md and out/*.jsonl are written from the model, deterministically, in the portfolio's own words."""

from __future__ import annotations

import json

from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.pack import Pack
from teardown_kit.cross.portfolio import Portfolio


def written(an: Analysis):
    return {f.name: f.read_text() for f in Pack(an).write()}


def test_the_pack_is_deterministic_and_idempotent(an: Analysis, root):
    first = written(an)
    second = written(Analysis(Portfolio.load(root)))  # a fresh analysis, a second run
    assert first == second
    assert set(first) == {
        "jobs.md",
        "decision-grid.md",
        "decision-grid.jsonl",
        "backlog.md",
        "backlog.jsonl",
        "whitespace.md",
        "whitespace.jsonl",
        "findings.md",
    }
    assert (root / "docs/findings.md").is_file() and (
        root / "out/backlog.jsonl"
    ).is_file()
    assert all(t.endswith("\n") for t in first.values())


def test_backlog_jsonl_keeps_the_public_keys_in_order_under_the_portfolios_version_key(
    an: Analysis,
):
    rows = [json.loads(ln) for ln in written(an)["backlog.jsonl"].splitlines()]
    assert list(rows[0]) == ["id", "title", "summary", "acme_version", "jobs", "sources", "products", "derived", "J", "j_max", "j_bonus", "E", "e_parts", "k", "C", "value", "effort", "effort_basis", "effort_note", "fit", "fit_note", "risks", "unknowns", "n_claims", "priority", "rank"]  # fmt: skip
    assert [(r["id"], r["value"], r["priority"], r["rank"]) for r in rows] == [
        ("B1", 25.5, 1, 1),
        ("B2", 6.9, 2, 2),
        ("B3", 1.2, 3, 3),
    ]
    assert rows[0]["acme_version"].startswith("Print the pill")


def test_a_source_derived_from_a_brief_is_marked_in_every_output(an: Analysis):
    out = written(an)
    rows = {
        json.loads(ln)["id"]: json.loads(ln) for ln in out["backlog.jsonl"].splitlines()
    }
    assert (
        rows["B1"]["derived"] == ["beta:bd-f-01"]
        and rows["B2"]["derived"] == []
        and rows["B3"]["derived"] == ["beta:bd-f-02"]
    )
    assert (
        "BE bd-f-01 (derived from the briefs)" in out["backlog.md"]
        and "AL P1;" in out["backlog.md"]
        and "AL P1 (derived" not in out["backlog.md"]
    )
    assert "37" not in out["backlog.md"]  # no number of any real portfolio
    assert (
        "4 source patterns (Alpha 2, and 2 Beta items derived from the UX-choice lists of its briefs, because Beta has no `patterns.jsonl`)"
        in out["backlog.md"]
    )


def test_decision_grid_jsonl_holds_cells_scores_and_the_type_notes_under_the_notes_key(
    an: Analysis,
):
    rows = {
        json.loads(ln)["id"]: json.loads(ln)
        for ln in written(an)["decision-grid.jsonl"].splitlines()
    }
    t1 = rows["T1"]
    assert t1["acme"] == {
        "low_device": "No image assets, so it works on a basic phone."
    }
    assert (
        t1["scores"]["value"],
        t1["scores"]["rank"],
        t1["convergence"]["label"],
        t1["convergence"]["k"],
    ) == (12.75, 1, "converged", 2)
    assert (
        t1["cells"]["alpha"]["decisions"][0]["stamp"] == "mockup"
        and t1["cells"]["alpha"]["crop"]["path"] == "alpha/corpus/screens/s1.png"
    )
    assert (
        rows["T3"]["cells"]["alpha"]["decisions"][0]["seen"] == "string"
        and rows["T3"]["cells"]["alpha"]["crop"] is None
    )  # UI text: no picture, no crop
    assert [r["scores"]["rank"] for r in rows.values()] == [
        1,
        3,
        2,
        4,
    ]  # by type id; rank is by value


def test_every_word_is_the_portfolios_not_a_hard_coded_product(
    an: Analysis, root, edit
):
    out = written(an)
    assert (
        "Jobs to be done for Acme's actors" in out["jobs.md"]
        and "Acme relevance" in out["jobs.md"]
        and "the two teardowns (Alpha, Beta)" in out["jobs.md"]
    )
    assert (
        "Acme fit: two parts scored 0 to 2 (Works offline, Local language), total 0 to 4."
        in out["backlog.md"]
    )
    assert (
        "**Acme version (OUR READ).** Print the pill" in out["backlog.md"]
        and "**Acme angle (OUR READ).**" in out["whitespace.md"]
    )
    assert "Low-device: No image assets" in out["decision-grid.md"]
    edit(root, "portfolio.toml", 'product_name = "Acme"', 'product_name = ""')
    plain = written(Analysis(Portfolio.load(root)))
    assert (
        "Jobs to be done for the product's actors" in plain["jobs.md"]
        and "Acme" not in plain["backlog.md"]
    )


def test_the_stamp_words_are_the_portfolios(root, edit):
    edit(
        root,
        "portfolio.toml",
        "[control",
        '[stamp.label]\ntp = "THIRD-PARTY LIVE"\n\n[control',
    )
    out = written(Analysis(Portfolio.load(root)))
    assert (
        "[THIRD-PARTY LIVE]" in out["jobs.md"] and "[THIRD-PARTY]" not in out["jobs.md"]
    )


def test_findings_list_the_judgement_files_findings_and_the_loaders(root, edit):
    edit(root, "beta/briefs/flow.md", "[c:b-02]", "[c:b-02] [c:zz-99]")
    out = written(Analysis(Portfolio.load(root)))
    assert (
        "## F01 beta/out/replicate/" in out["findings.md"]
        and "## L01 loader" in out["findings.md"]
        and "zz-99" in out["findings.md"]
    )


def test_the_pack_markdown_says_no_demand_data_was_used(an: Analysis):
    out = written(an)
    assert "No external demand data was used." in out["jobs.md"]
    assert (
        "A job's score says how much we would bet on it, not how many people want it."
        in out["jobs.md"]
    )
