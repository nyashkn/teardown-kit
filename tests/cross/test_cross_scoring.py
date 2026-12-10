"""The scores, worked out by hand on the example portfolio (see conftest). Every expected number below is a small sum of the rubric in
fixtures/example/data/weights.toml: J = ((f + p) / 2) x weight(r); value = J_item x E x C; C = 1 + 0.5 x (k - 1).
"""

from __future__ import annotations

import pytest

from teardown_kit.cross import weights as wt
from teardown_kit.cross.analysis import Analysis


def by_id(rows):
    return {r["id"]: r for r in rows}


def test_job_importance_and_evidence_strength(an: Analysis):
    s = an.job_scores()
    # J1 f5 p3 r3: (5 + 3) / 2 x 1.0; J2 f4 p4 r2: 4 x 0.8; J3 f2 p2 r1: 2 x 0.6
    assert {j: v["J"] for j, v in s.items()} == {"J1": 4.0, "J2": 3.2, "J3": 1.2}
    # J1: claims of both products + a decision = any, two products, a screen decision (no third-party row); J2: a review is third-party + a pattern
    assert (
        s["J1"]["e_parts"]
        == {
            "any": 1,
            "two_products": 1,
            "three_products": 0,
            "third_party": 0,
            "built_for": 1,
        }
        and s["J1"]["E"] == 3
    )
    assert (
        s["J2"]["e_parts"]
        == {
            "any": 1,
            "two_products": 0,
            "three_products": 0,
            "third_party": 1,
            "built_for": 1,
        }
        and s["J2"]["E"] == 3
    )
    assert s["J3"]["E"] == 1


def test_decision_types_converge_split_or_stand_alone(an: Analysis):
    t = by_id(an.type_rows())
    assert {k: v["convergence"] for k, v in t.items()} == {
        "T1": "converged",
        "T2": "mixed",
        "T3": "single",
        "T4": "single",
    }
    # T1: both products choose the pill, so k = 2 and C = 1.5; J_item = 4.0 + 0.25 breadth; E = any + two products
    assert (
        t["T1"]["J"],
        t["T1"]["E"],
        t["T1"]["k"],
        t["T1"]["C"],
        t["T1"]["value"],
    ) == (4.25, 2, 2, 1.5, 12.75)
    # T2: one option each, k = 1; the app picture is observed UI, the other row is UI text
    assert (t["T2"]["J"], t["T2"]["E"], t["T2"]["k"], t["T2"]["value"]) == (
        3.2,
        3,
        1,
        9.6,
    )
    assert t["T2"]["e_parts"] == {
        "any": 1,
        "three_decisions": 0,
        "third_party": 0,
        "two_products": 1,
        "observed_ui": 1,
    }
    # T3: two decisions of one product, one on a third-party picture
    assert (t["T3"]["E"], t["T3"]["value"], t["T3"]["n_decisions"]) == (3, 12.0, 2)
    assert (t["T4"]["E"], t["T4"]["value"]) == (1, 1.2)
    assert [r["id"] for r in an.rank_types()] == ["T1", "T3", "T2", "T4"]


def test_backlog_rows_value_priority_and_rank(an: Analysis):
    b = by_id(an.backlog_rows())
    # B1: J 4.0 + 0.25, E = any + 4 distinct claims + a third-party claim + two products (no observed UI), C = 1.5
    assert (
        b["B1"]["J"],
        b["B1"]["E"],
        b["B1"]["C"],
        b["B1"]["value"],
        b["B1"]["priority"],
        b["B1"]["rank"],
    ) == (4.25, 4, 1.5, 25.5, 1, 1)
    # B2: J 3.2 + 0.25, E = any + 3 claims, one product
    assert (
        b["B2"]["J"],
        b["B2"]["E"],
        b["B2"]["k"],
        b["B2"]["value"],
        b["B2"]["priority"],
        b["B2"]["rank"],
    ) == (3.45, 2, 1, 6.9, 2, 2)
    assert (b["B3"]["value"], b["B3"]["priority"], b["B3"]["rank"]) == (1.2, 3, 3)
    # effort: the median of the sources' efforts; a brief-derived source has none, so B3 carries its estimate
    assert (
        b["B1"]["effort"],
        b["B1"]["effort_basis"],
        b["B3"]["effort"],
        b["B3"]["effort_basis"],
    ) == ("S", "median", "M", "estimate")
    assert b["B1"]["fit"] == {"offline": 2, "language": 2, "total": 4}


def test_a_product_counts_once_however_many_patterns_it_contributes(an: Analysis):
    an.backlog_raw[0]["sources"] = {
        "alpha": ["P1", "P2"]
    }  # two alpha patterns in one row
    an._base = None
    row = by_id(an.backlog_rows())["B1"]
    assert row["k"] == 1 and row["C"] == 1.0 and row["products"] == ["alpha"]
    assert (
        row["E"] == 3
    )  # any + 3 or more claims + a third-party claim; not two products


def test_effort_median_is_rounded_up(an: Analysis):
    an.backlog_raw[0]["sources"] = {
        "alpha": ["P1", "P2"]
    }  # efforts S (1) and M (2): median 1.5, rounded up to 2
    an._base = None
    assert by_id(an.backlog_rows())["B1"]["effort"] == "M"


def test_priority_rules_and_the_effort_modes(an: Analysis):
    def rows(**sections):
        return by_id(an.backlog_rows(wt.deep_merge(an.W, sections)))

    assert (
        rows(priority={"fit_min": {"offline": 2}})["B2"]["priority"] == 3
    )  # a fit part below its minimum
    assert rows(priority={"fit_min": {"offline": 2}})["B1"]["priority"] == 1
    assert (
        rows(priority={"p1_value": 30.0})["B1"]["priority"] == 2
    )  # 25.5 is below the new P1 threshold
    assert (
        rows(priority={"min_fit_p1": 5})["B1"]["priority"] == 2
    )  # fit total 4 is below 5
    an.backlog_raw[0]["effort_override"] = "L"
    an._base = None
    assert rows()["B1"]["priority"] == 2  # as-is: effort L blocks priority 1
    divided = rows(item={"effort_mode": "divide"})["B1"]
    assert (divided["value"], divided["benefit"], divided["priority"]) == (
        17.0,
        25.5,
        1,
    )  # 25.5 x M / L; the L rule is off
    assert (
        rows(item={"effort_mode": "ignore"})["B1"]["priority"] == 1
    )  # ignored: effort neither blocks P1 nor breaks ties


def test_job_override_mutes_a_job_and_the_row_loses_its_breadth_bonus(
    an: Analysis, tmp_path
):
    f = tmp_path / "w.toml"
    f.write_text("[job_override]\nJ1 = 0\n")
    w = an.load_weights(f)
    assert an.job_J(w)["J1"] == 0
    b = by_id(an.backlog_rows(w))
    assert (b["B1"]["J"], b["B1"]["value"]) == (
        3.2,
        19.2,
    )  # only J2 counts: no bonus, 3.2 x 4 x 1.5
    assert by_id(an.type_rows(w))["T3"]["value"] == 0.0  # its only job is muted


def test_job_override_replaces_the_computed_importance(an: Analysis):
    w = wt.deep_merge(an.W, {"job_override": {"J3": 5.0}})
    assert an.job_J(w)["J3"] == 5.0
    assert by_id(an.type_rows(w))["T4"]["value"] == 5.0  # 5.0 x E 1 x C 1


def test_excluding_derived_sources_rescores_the_rows_on_what_remains(an: Analysis):
    rows = by_id(
        an.backlog_rows(wt.deep_merge(an.W, {"filter": {"exclude_derived": True}}))
    )
    assert "B3" not in rows  # its only source was derived from a brief
    assert (rows["B1"]["k"], rows["B1"]["E"], rows["B1"]["value"]) == (
        1,
        3,
        12.75,
    )  # alpha alone: 4.25 x 3 x 1.0
    assert rows["B1"]["derived"] == []


def test_filtering_a_product_out_rescoress_and_hides_rows_without_it(an: Analysis):
    rows = by_id(
        an.backlog_rows(wt.deep_merge(an.W, {"filter": {"products": ["alpha"]}}))
    )
    assert set(rows) == {"B1", "B2"} and rows["B1"]["k"] == 1
    types = by_id(
        an.type_rows(wt.deep_merge(an.W, {"filter": {"products": ["alpha"]}}))
    )
    assert types["T1"]["convergence"] == "single" and types["T4"]["products"] == []


def test_filters_hide_rows_after_scoring(an: Analysis):
    only_tp = an.backlog_rows(
        wt.deep_merge(an.W, {"filter": {"only_third_party": True}})
    )
    assert [r["id"] for r in only_tp] == [
        "B1"
    ]  # the only row with a third-party claim or picture
    assert [
        r["id"]
        for r in an.backlog_rows(wt.deep_merge(an.W, {"filter": {"effort": ["M"]}}))
    ] == ["B2", "B3"]
    assert [
        r["id"]
        for r in an.backlog_rows(
            wt.deep_merge(an.W, {"filter": {"lens": "lens-a:t-two"}})
        )
    ] == ["B2"]


def test_order_by_priority_lists_p1_rows_first_each_by_value(an: Analysis):
    w = wt.deep_merge(
        an.W, {"view": {"order_by": "priority"}, "job_override": {"J3": 5.0}}
    )
    ids = [(r["id"], r["priority"]) for r in an.backlog_rows(w)]
    assert [p for _, p in ids] == sorted(p for _, p in ids)


def test_ties_break_by_job_score_then_lower_effort_then_id(an: Analysis):
    rows = an.backlog_rows()
    rows_again = an.backlog_rows()
    assert (
        [r["id"] for r in rows] == [r["id"] for r in rows_again] == ["B1", "B2", "B3"]
    )
    # two rows with one value: the one with the larger J first
    an.backlog_raw[1]["jobs"] = ["J1"]
    an.backlog_raw[2]["jobs"] = ["J1"]
    an._base = None
    ranked = an.backlog_rows(
        wt.deep_merge(an.W, {"item": {"e_exponent": 0.0}, "job_override": {"J1": 2.0}})
    )
    assert [r["id"] for r in ranked][1:] == [
        "B2",
        "B3",
    ]  # equal J and E 1: effort M both, so by id


def test_presets_rank_under_their_own_weights(an: Analysis):
    assert list(an.presets) == ["default", "mute-j1", "fast"]
    muted = an.ranking(an.load_weights(preset="mute-j1"))
    assert by_id(muted)["B1"]["value"] == 19.2
    fast = by_id(an.ranking(an.load_weights(preset="fast")))
    assert fast["B1"]["value"] == 51.0  # 25.5 x M / S
    assert fast["B2"]["value"] == 6.9  # M stays as is


def test_unknown_preset_and_bad_weights_are_refused(an: Analysis, tmp_path):
    with pytest.raises(wt.WeightsError, match="unknown preset"):
        an.load_weights(preset="nope")
    for text, msg in [
        ("[item]\nnope = 1\n", "unknown keys"),
        ("[item]\ne_exponent = 3\n", "e_exponent"),
        ("[job]\npain_share = 2\n", "pain_share"),
        ("[job_override]\nJ9 = 1\n", "job_override"),
        ("[job_override]\nJ1 = 9\n", "job_override"),
        ("[priority.fit_min]\noffline = 3\n", "fit_min offline"),
        ("[priority.fit_min]\ncolour = 1\n", "not fit parts"),
        ("[filter]\nproducts = ['gamma']\n", "products or effort"),
        ('[view]\norder_by = "random"\n', "order_by"),
    ]:
        f = tmp_path / "w.toml"
        f.write_text(text)
        with pytest.raises(wt.WeightsError, match=msg):
            an.load_weights(f)


def test_a_portfolio_with_no_fit_parts_scores_without_fit(root, edit):
    from teardown_kit.cross.portfolio import Portfolio

    edit(
        root,
        "portfolio.toml",
        'fit_parts = [\n  { key = "offline", label = "Works offline" },\n  { key = "language", label = "Local language" },\n]\n',
        "fit_parts = []\n",
    )
    edit(
        root,
        "data/weights.toml",
        "fit_min = {offline = 0, language = 0}",
        "fit_min = {}",
    )
    edit(root, "data/weights.toml", "min_fit_p1 = 3", "min_fit_p1 = 0")
    edit(root, "data/weights.toml", "min_fit_p2 = 1", "min_fit_p2 = 0")
    an = Analysis(Portfolio.load(root))
    b = by_id(an.backlog_rows())
    assert (
        b["B1"]["fit"] == {"total": 0} and b["B1"]["priority"] == 1
    )  # value 25.5 alone decides
    assert b["B3"]["priority"] == 3


def test_a_measure_row_on_a_job_is_not_a_product(an: Analysis):
    # a measure counts every subject at once (p == "all"); it must neither crash the sort by product order nor count as a product
    before = an.job_scores()["J1"]
    an.jobs[0]["ev"].append({"k": "measure", "id": "offline"})
    an._res.pop("J1", None)
    after = an.job_scores()["J1"]
    assert "all" not in after["products"]
    assert (
        after["products"] == before["products"]
        and after["e_parts"] == before["e_parts"]
    )


def test_a_type_that_serves_no_job_scores_zero_in_the_check_too():
    from teardown_kit.cross.check import Checker

    c = object.__new__(Checker)
    c.W = {"item": {"breadth_cap": 0.5, "breadth_bonus": 0.25}}
    assert c.item_J([], {}) == 0.0
