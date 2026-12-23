from teardown_kit.cross.comments import place, tree


def test_pick_keeps_a_feature_only_when_sure_and_inside_the_area():
    def ans(area, feature, p):
        f = {"choice": feature, "probabilities": {feature: p}}
        return {"a_price": {"choice": area}, "f_price": f}

    known = {"admin.billing.plans", "score.auto.modes"}
    good = ans("admin.billing", "admin.billing.plans", 0.9)
    assert place.pick(good, "price", known) == ("admin.billing", "admin.billing.plans")
    unsure = ans("admin.billing", "admin.billing.plans", 0.4)
    assert place.pick(unsure, "price", known) == ("admin.billing", "")
    elsewhere = ans("admin.billing", "score.auto.modes", 0.9)
    assert place.pick(elsewhere, "price", known) == ("admin.billing", "")
    assert place.pick(ans("none", "none", 0.9), "price", known) == ("", "")


def test_a_comment_counts_once_per_row_in_up_to_three_places():
    row = {
        "src": "s",
        "places": [
            ["price", "complaint", "admin.billing", ""],
            ["ads", "complaint", "admin.billing", ""],
            ["reliability", "complaint", "quality.reliability", ""],
        ],
    }
    got = tree.tally([row], tree.by_area)
    assert got["admin.billing", "complaint"] == {"a1": 1, "a3": 1, "s1": 1, "s3": 1}
    assert got["quality.reliability", "complaint"] == {"a3": 1, "s3": 1}


def test_months_cover_the_last_eight_years_up_to_the_newest_dated_comment():
    rows = [
        {"date": d} for d in ("2026-03-01", "2019-12", "2018-01-01", "9mo ago", None)
    ]
    got = tree.months(rows)
    assert (next(iter(got)), list(got)[-1], len(got)) == ("2019-01", "2026-03", 87)
    assert {m: len(v) for m, v in got.items() if v} == {"2019-12": 1, "2026-03": 1}
