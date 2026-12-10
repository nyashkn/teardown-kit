"""The data gates: every reference resolves, every decision is in exactly one grid cell, every pattern in exactly one backlog row.
Each test breaks the example portfolio in one way and requires the gate to name it (a gate is not done until it has caught a bad case)."""

from __future__ import annotations

import pytest

from teardown_kit.cross import validate
from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.portfolio import Portfolio, PortfolioError


def has(problems, *words):
    return any(all(w in p for w in words) for p in problems)


def test_the_example_portfolio_is_clean(an):
    assert validate.problems(an) == []


def test_a_grid_cell_citing_a_decision_that_does_not_exist(an):
    an.grid[0]["cell"]["alpha"]["ids"] = ["D99"]
    problems = validate.problems(an)
    assert has(problems, "T1.alpha", "D99", "does not exist")
    assert has(
        problems, "alpha:D01", "in no grid cell"
    )  # and the real one is now unplaced


def test_a_decision_in_two_grid_cells(an):
    an.grid[1]["cell"]["alpha"]["ids"] = ["D02", "D01"]
    problems = validate.problems(an)
    assert has(problems, "alpha:D01", "2 cells")


def test_a_decision_in_no_cell(an):
    an.grid = [t for t in an.grid if t["id"] != "T4"]
    assert has(validate.problems(an), "beta:D03", "no grid cell")


def test_grid_options_notes_jobs_and_products_are_checked(an):
    an.grid[0]["cell"]["alpha"]["opts"] = ["pill", "ring"]
    an.grid[0]["jobs"] = ["J1", "J9"]
    an.grid[1]["acme_low"] = ""
    an.grid[2]["cell"]["gamma"] = {"ids": ["D01"], "opts": ["modal"], "text": "x"}
    problems = validate.problems(an)
    assert has(problems, "T1.alpha", "option ring is not defined")
    assert has(problems, "T1", "unknown job J9")
    assert has(problems, "T2", "missing acme_low")
    assert has(problems, "T3", "unknown product gamma")


def test_a_pattern_in_no_backlog_row_or_two_rows_or_unknown(an):
    an.backlog_raw[1]["sources"] = {
        "alpha": ["P1", "P9"]
    }  # P1 is now in B1 and B2, P2 in none, P9 does not exist
    problems = validate.problems(an)
    assert has(problems, "alpha:P1", "2 backlog rows")
    assert has(problems, "alpha:P2", "no backlog row")
    assert has(problems, "B2", "alpha:P9 does not exist")


def test_backlog_fit_effort_and_jobs_are_checked(an):
    an.backlog_raw[0]["fit"]["offline"] = 3
    an.backlog_raw[2].pop("effort_estimate")
    an.backlog_raw[1]["jobs"] = ["J2", "J7"]
    problems = validate.problems(an)
    assert has(problems, "B1", "fit offline must be 0, 1 or 2")
    assert has(
        problems, "B3", "effort_estimate"
    )  # a derived-only row needs an estimate
    assert has(problems, "B2", "unknown job J7")


def test_evidence_that_does_not_resolve_is_reported_with_its_kind(an):
    an.jobs[0]["ev"][0]["r"] = "zz-99"  # a claim
    an.jobs[1]["ev"][1]["r"] = "play.jsonl#9"  # a review
    an.whitespace_raw[0]["ev"][1]["q"] = "a sentence the file never says"  # a gap quote
    an.whitespace_raw[0]["ev"][2]["path"] = "themes.fast"  # a theme path
    an.whitespace_raw[0]["ev"].append({"k": "measure", "id": "nope"})
    problems = validate.problems(an)
    assert has(problems, "J1", "claim alpha zz-99")
    assert has(problems, "J2", "review alpha play.jsonl#9")
    assert has(problems, "W1", "quote not found in beta/out/gaps.md")
    assert has(problems, "W1", "theme", "themes.fast")
    assert has(problems, "W1", "measure", "nope")


def test_job_scores_and_ids_are_checked(an):
    an.jobs[0]["f"] = 9
    an.jobs[1]["r"] = 7
    an.jobs[2]["id"] = "J1"
    problems = validate.problems(an)
    assert has(problems, "duplicate ids")
    assert has(problems, "score out of range")


def test_a_picture_no_origin_rule_covers_is_an_error_not_a_guess(root, edit):
    edit(
        root,
        "portfolio.toml",
        '[[subject.picture]]\nprefix = "corpus/screens-3p/"\norigin = "tp"\n',
        "",
    )
    problems = validate.problems(Analysis(Portfolio.load(root)))
    assert has(problems, "no origin rule for picture corpus/screens-3p/tp1.png")


def test_a_brief_that_cites_what_is_not_there_is_a_loader_problem(root, edit):
    edit(root, "beta/briefs/flow.md", "[c:b-02]", "[c:zz-99] See `nope.png`.")
    problems = validate.problems(Analysis(Portfolio.load(root)))
    assert has(problems, "loader:", "zz-99", "not in any claims directory")
    assert has(problems, "loader:", "nope.png", "not on disk")


def test_a_subject_with_no_claims_is_a_config_error(root, edit):
    edit(
        root,
        "portfolio.toml",
        'path = "alpha"',
        'path = "alpha"\nclaims = "evidence/nothing*"',
    )
    assert has(
        validate.problems(Analysis(Portfolio.load(root))), "subject alpha", "no claims"
    )


def test_group_order_can_be_fixed_and_a_type_outside_it_is_reported(root, edit):
    edit(
        root,
        "portfolio.toml",
        'lenses = "lenses"',
        'lenses = "lenses"\ngroups = ["Result", "Capture"]',
    )
    assert has(
        validate.problems(Analysis(Portfolio.load(root))),
        "T4",
        "group Empty",
        "not in portfolio.toml groups",
    )


def test_a_headline_measure_that_is_not_defined_is_reported(root, edit):
    edit(
        root,
        "portfolio.toml",
        'headline_measure = "offline"',
        'headline_measure = "ghost"',
    )
    assert has(
        validate.problems(Analysis(Portfolio.load(root))), "headline_measure ghost"
    )


def test_a_portfolio_with_one_subject_is_refused(root):
    f = root / "portfolio.toml"
    f.write_text(f.read_text().split('[[subject]]\nkey = "beta"')[0])
    with pytest.raises(PortfolioError, match="at least two"):
        Portfolio.load(root)


def test_missing_and_repeated_subjects_are_refused(root, edit):
    edit(root, "portfolio.toml", 'path = "beta"', 'path = "elsewhere"')
    with pytest.raises(PortfolioError, match="elsewhere"):
        Portfolio.load(root)
    edit(root, "portfolio.toml", 'path = "elsewhere"', 'path = "beta"')
    edit(root, "portfolio.toml", 'short = "BE"', 'short = "AL"')
    with pytest.raises(PortfolioError, match="share a short"):
        Portfolio.load(root)


def test_an_empty_portfolio_reports_what_is_missing_instead_of_crashing(root):
    for f in ("jobs", "grid", "backlog"):
        (root / "data" / f"{f}.toml").write_text("")
    problems = validate.problems(Analysis(Portfolio.load(root)))
    assert (
        has(problems, "jobs.toml has no [[job]]")
        and has(problems, "no [[type]]")
        and has(problems, "no [[item]]")
    )
