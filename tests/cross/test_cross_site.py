"""The cross site: build, check, the self-test's defects, and the Re-weight engine against the scorer (run under node or bun)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest
from conftest import FIXTURE, PICTURES, png

from teardown_kit.cross import check as cc
from teardown_kit.cross import weights as wt
from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.pack import Pack
from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.cross.selftest import defects, selftest
from teardown_kit.cross.shell import PAGES
from teardown_kit.cross.site import Site

RUNTIME = cc.js_runtime()
needs_js = pytest.mark.skipif(
    RUNTIME is None,
    reason="no node or bun on PATH: the engine parity gate cannot run here (it must run in `cross check`)",
)
JS = "require" if RUNTIME else "skip"


def build(root, **edits):
    for rel, (old, new) in edits.items():
        f = root / rel
        f.write_text(f.read_text().replace(old, new, 1))
    an = Analysis(Portfolio.load(root))
    Pack(an).write()
    site = Site(an)
    site.write()
    return an, site


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("built") / "example"
    shutil.copytree(FIXTURE, root)
    for s, files in PICTURES.items():
        for f in files:
            png(root / s / f)
    an, site = build(root)
    return root, an, site


def broken_copy(built, tmp_path, page, pat, rep, flags=re.DOTALL):
    _root, _an, site = built
    copy = tmp_path / "copy"
    shutil.copytree(site.out, copy, ignore=shutil.ignore_patterns("img"))
    (copy / "img").symlink_to(site.out / "img")
    text = (copy / f"{page}.html").read_text()
    new, n = re.subn(pat, rep, text, count=1, flags=flags)
    assert n, f"{pat} does not match {page}"
    (copy / f"{page}.html").write_text(new)
    return copy


def test_every_page_is_built_and_the_site_checks_clean(built):
    _root, an, site = built
    assert (
        {f.stem for f in site.out.glob("*.html")}
        == set(PAGES)
        == {"index", "jobs", "grid", "backlog", "weights", "whitespace", "method"}
    )
    problems, _notes = cc.check(an, site.out, JS)
    assert problems == []
    assert (
        len(site.figs) == 5
    )  # s1 of alpha (crop and thumbnail), s1 of beta, the app picture and the third-party picture


def test_the_pages_speak_for_the_portfolio_and_mark_what_is_derived(built):
    _root, _an, site = built
    index = (site.out / "index.html").read_text()
    assert "<title>Overview | Cross-product teardown for Acme</title>" in index
    assert (
        "Two teardowns, one backlog" in index
        and "against what Acme must do for classroom teachers" in index
    )
    assert "1 of 6 claims in the two teardowns mention offline use" in index
    backlog = (site.out / "backlog.html").read_text()
    assert (
        backlog.count('<span class="tag">derived from the briefs</span>') == 2
    )  # B1's beta source and B3's; alpha's own pattern is not
    assert (
        "Beta has no pattern file: its sources are derived from the UX-choice lists of its briefs and counted once"
        in backlog
    )
    assert "Acme version" in backlog and "Works offline 2" in backlog
    assert "SchoolAI" not in backlog and "Kuze" not in backlog
    weights = (site.out / "weights.html").read_text()
    assert "Core job weight" in weights  # a [control] label override of portfolio.toml


def test_overview_numbers_and_the_first_rows_come_from_the_model(built):
    _root, _an, site = built
    index = (site.out / "index.html").read_text()
    assert "1 of 3 backlog rows are priority 1 (1 next, 1 later)" in index
    assert (
        "2 of 4 decision types are converged" not in index
        and "1 of 4 decision types are converged (two or more products make the same choice), 0 split, 1 mixed, 2 seen in one product only"
        in index
    )
    assert re.findall(r'<span class="id">(B\d)</span>', index.split("The ten rows")[1])[
        :3
    ] == ["B1", "B2", "B3"]


@needs_js
def test_the_selftest_generates_defects_from_the_pages_and_every_one_is_caught(
    built, capsys
):
    _root, an, site = built
    raw = {f.stem: f.read_text() for f in site.out.glob("*.html")}
    cases = defects(raw, an)
    cats = {c[4] for c in cases}
    assert {
        "stamp",
        "evidence",
        "grid",
        "score",
        "picture",
        "a11y",
        "anchor",
        "backlog",
        "count",
        "structure",
        "hygiene",
        "weights",
    } <= cats
    assert len(cases) >= 35
    assert selftest(an, site.out, JS) == 0
    out = capsys.readouterr().out
    assert (
        "MISSED" not in out
        and "STALE" not in out
        and f"{len(cases)} of {len(cases)} defects caught" in out
    )


def test_a_page_with_a_stamp_missing_a_wrong_score_or_a_dead_link_is_refused(
    built, tmp_path
):
    _root, an, _site = built
    for page, pat, rep, cat in [
        (
            "grid",
            r'(<span class="crop[^"]*"[^>]*><img[^>]*>(?:<i class="bx"[^>]*></i>)?)<span class="stamp[^>]*>[^<]*</span>',
            r"\1",
            "stamp",
        ),
        (
            "backlog",
            r"(value = J x E x C = [\d.]+ x \d x [\d.]+ = )[\d.]+",
            r"\g<1>99",
            "score",
        ),
        (
            "index",
            r'href="backlog.html#det-B1"',
            'href="backlog.html#det-B9"',
            "anchor",
        ),
        ("jobs", r"<q>[^<]*</q>", "<q>invented</q>", "evidence"),
    ]:
        problems, _ = cc.check(
            an, broken_copy(built, tmp_path / page, page, pat, rep), "skip"
        )
        assert any(f"[{cat}]" in p for p in problems), (page, problems[:3])


def test_a_check_without_a_js_runtime_fails_unless_the_parity_gate_was_skipped_on_purpose(
    built, monkeypatch
):
    _root, an, site = built
    monkeypatch.setattr(cc, "js_runtime", lambda: None)
    problems, _ = cc.check(an, site.out, "require")
    assert any(
        "no node or bun on PATH" in p and "parity gate has not run" in p
        for p in problems
    )
    problems, notes = cc.check(an, site.out, "skip")
    assert problems == [] and any("parity gate SKIPPED" in n for n in notes)


def test_skipping_the_parity_gate_never_runs_the_engine_and_says_so(built, monkeypatch):
    _root, an, site = built

    def no_run(*_a, **_k):
        raise AssertionError("the engine was run")

    monkeypatch.setattr(cc.subprocess, "run", no_run)
    problems, notes = cc.check(an, site.out, "skip")
    assert problems == [] and any("parity gate SKIPPED" in n for n in notes)


def test_the_selftest_without_the_parity_gate_skips_only_the_defect_that_gate_alone_sees(
    built, capsys
):
    _root, an, site = built
    assert selftest(an, site.out, "skip") == 0
    out = capsys.readouterr().out
    assert "skipped [weights] the Re-weight engine changed" in out
    assert "MISSED" not in out and "need the parity gate (not run)" in out


def test_a_printed_python_value_is_a_rendering_accident_but_english_none_is_not():
    for accident in ("the score is None", "None", "value NaN", "undefined here"):
        assert cc.RENDER_ACCIDENT.search(accident), accident
    for prose in (
        "None of the four products states offline use.",
        "None are third-party.",
        "none",
    ):
        assert not cc.RENDER_ACCIDENT.search(prose), prose


def test_a_missing_site_is_a_message_not_a_crash(an, tmp_path):
    problems, _ = cc.check(an, tmp_path / "nowhere", "skip")
    assert len(problems) == 1 and "run `teardown-kit cross site` first" in problems[0]


@needs_js
def test_the_engine_ranks_exactly_as_the_scorer_for_every_weight_set(built):
    _root, an, site = built
    ck = cc.Checker(an, site.out, "require")
    cases = ck.cases()
    assert {
        "default",
        "job override",
        "effort divide",
        "exclude derived",
        "preset:mute-j1",
        "preset:fast",
    } <= {c["name"] for c in cases}
    ck.parity()
    assert ck.problems == []


@needs_js
def test_the_parity_gate_catches_an_engine_that_ranks_differently(built, tmp_path):
    _root, an, _site = built
    # the engine is patched to ignore the evidence exponent, as a careless edit would; the data is untouched
    copy = broken_copy(
        built,
        tmp_path,
        "weights",
        r"Math\.pow\(E, Number\(w\.item\.e_exponent\)\)",
        "E",
    )
    ck = cc.Checker(an, copy, "require")
    ck.parity()
    assert any(
        "engine and scorer differ under 'pain mix and exponent'" in p
        for p in ck.problems
    ), ck.problems


@needs_js
def test_the_exported_weights_file_reproduces_the_ranking_through_the_scorer(
    built, tmp_path
):
    _root, an, site = built
    cases = [
        {
            "name": "x",
            "weights": {"job_override": {"J1": 0}, "item": {"effort_mode": "divide"}},
        }
    ]
    (tmp_path / "c.json").write_text(json.dumps(cases))
    r = subprocess.run(
        [
            RUNTIME,
            str(cc.RW_RUN),
            str(site.out / "weights.html"),
            str(tmp_path / "c.json"),
            str(tmp_path / "o.json"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads((tmp_path / "o.json").read_text())[0]
    (tmp_path / "w.toml").write_text(out["toml"])
    w = an.load_weights(tmp_path / "w.toml")
    assert w["job_override"] == {"J1": 0} and w["item"]["effort_mode"] == "divide"
    assert an.ranking(w) == an.ranking(
        an.check_weights(wt.deep_merge(an.load_weights(), cases[0]["weights"]))
    )
    assert r.returncode == 0


def test_pictures_are_copied_when_sips_is_missing(root, monkeypatch):
    monkeypatch.setattr(
        "teardown_kit.cross.site.shrink",
        lambda src, cache, name, maxdim, quality=60: src,
    )
    an, site = build(root)
    assert {p.suffix for p in site.img.iterdir()} == {".png"}
    problems, _ = cc.check(an, site.out, JS)
    assert problems == []


def test_a_portfolio_whose_default_divides_by_effort_builds_and_checks(root):
    an, site = build(
        root,
        **{"data/weights.toml": ('effort_mode = "as-is"', 'effort_mode = "divide"')},
    )
    assert an.backlog_rows()[0]["value"] == 51.0  # 25.5 x M / S
    html = (site.out / "backlog.html").read_text()
    assert (
        "Effort divides it: x 2 / 1 = 51" in html
        and "value = J x E x C = 4.25 x 4 x 1.5 = 25.5" in html
    )
    problems, _ = cc.check(an, site.out, JS)
    assert problems == []


def test_a_portfolio_without_fit_parts_builds_and_checks(root, edit):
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
    an, site = build(root)
    html = (site.out / "backlog.html").read_text()
    assert 'data-skey="fit"' not in html and "Fit:" not in html
    problems, _ = cc.check(an, site.out, JS)
    assert problems == []


def test_the_palette_and_the_mark_come_from_portfolio_toml(root, edit):
    edit(
        root,
        "portfolio.toml",
        'product_name = "Acme"',
        'product_name = "Acme"\nmark = "Q"',
    )
    edit(
        root,
        "portfolio.toml",
        "[control",
        '[palette.light]\nbrand = "#112233"\n\n[control',
    )
    _an, site = build(root)
    html = (site.out / "index.html").read_text()
    assert ":root{--brand:#112233}" in html and '<i aria-hidden="true">Q</i>' in html
