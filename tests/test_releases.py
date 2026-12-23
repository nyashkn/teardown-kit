"""The release-log analysis: the verbatim rule, ids, state rules, the paid labelling path (stubbed) and both pages."""

import gzip
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from teardown_kit.cli import main
from teardown_kit.cross import check as cc
from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.pack import Pack
from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.cross.site import Site
from teardown_kit.providers import decide_releases
from teardown_kit.releases import audit, treepage
from teardown_kit.releases.data import Product, ReleasesError, load_log
from teardown_kit.releases.graph import JUDGES, graph, settled, state_of

CROSS = Path(__file__).parent / "cross"

CONFIG = """[product]
name = "{name}"
[users]
teacher = ["Teacher", "teaches"]
student = ["Student", "learns"]
"""
# date, text; "mark" in a text means area score.auto, else quality.usability
LOG = [
    ("2025-01-05", "Added mark export for teachers"),
    ("2025-02-01", "Added sign-in with Google"),
    ("2026-06-03", "Faster mark upload"),
    ("2026-12-01", "Fixed a bug in mark totals"),
]
FEATURES = (
    "key\tusers\tjobs\tbacklog\tname\twhat\n"
    "score.auto.mcq\tteacher\tJ1\t\tMark tools\tmarking\n"
    "quality.usability\tteacher,student\t\t\tThe rest\tother\n"
)


def product(folder: Path, name: str = "Alpha") -> Path:
    rel = folder / "releases"
    (rel / "raw").mkdir(parents=True)
    (rel / "config.toml").write_text(CONFIG.format(name=name))
    (rel / "raw" / "page.md").write_text(
        "# Notes\n"
        + "".join(f"- **{t.split()[0]}** {t.partition(' ')[2]}\n" for _, t in LOG)
    )
    write_log(rel, LOG)
    (rel / "features.tsv").write_text(FEATURES)
    return folder


def write_log(rel: Path, rows, raw: str = "raw/page.md") -> None:
    (rel / "log.jsonl").write_text(
        "".join(
            json.dumps({"date": d, "precision": "day", "text": t, "section": "", "url": "https://x.test/n", "raw": raw}) + "\n"
            for d, t in rows
        )
    )  # fmt: skip


@pytest.fixture()
def calls(monkeypatch) -> list[dict]:
    """A stand-in for the Decisions API: capability from the text, teacher, 'new', no widening."""
    seen: list[dict] = []

    def transport(url, headers, body, timeout):
        seen.append(body)
        bullets = json.loads(body["state"][0])["bullets"]
        answers = {}
        for key, q in body["questions"].items():
            letter, i = key[0], key[1:]
            if q["type"] == "noul":
                answers[key] = {"type": "noul", "noul": 0.1}
                continue
            pick = {
                "c": "score.auto" if "mark" in bullets[i] else "quality.usability",
                "p": "teacher",
                "t": "new",
            }.get(letter)
            answers[key] = {
                "type": "choice",
                "choice": pick or next(iter(q["criteria"])),
            }
        return {"answers": answers, "usage": {"cost": 0.001}}

    monkeypatch.setattr(decide_releases, "_urllib_transport", transport)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    return seen


def test_check_fails_on_a_line_that_is_not_in_the_page(tmp_path, capsys):
    s = product(tmp_path / "alpha")
    assert main(["releases", "check", "--subject", str(s)]) == 0
    write_log(s / "releases", [*LOG, ("2026-12-02", "Added AI marking of essays")])
    assert main(["releases", "check", "--subject", str(s)]) == 1
    assert "not verbatim" in capsys.readouterr().out


def test_check_reads_json_snapshots_and_joined_title_and_description(tmp_path):
    s = product(tmp_path / "alpha")
    (s / "releases" / "raw" / "api.json").write_text(
        json.dumps([{"title": "Dark mode", "body": "Now in “Settings”\n"}])
    )
    write_log(
        s / "releases",
        [("2026-01-01", "Dark mode: Now in “Settings”")],
        raw="raw/api.json",
    )
    assert main(["releases", "check", "--subject", str(s)]) == 0


def test_ids_survive_an_earlier_line(tmp_path):
    s = product(tmp_path / "alpha")
    before = {b["text"]: b["id"] for b in load_log(s / "releases")}
    write_log(s / "releases", [("2024-01-01", "Something older"), *LOG])
    after = {b["text"]: b["id"] for b in load_log(s / "releases")}
    assert all(after[t] == i for t, i in before.items())


@pytest.mark.parametrize(
    "mine, expected",
    [
        ("2025-01 2026-07 removed", "retired"),
        ("removed:2025-01 2026-07", "maintaining"),  # an earlier removal does not retire
        ("added:2026-07", "new"),
        ("2026-07", "maintaining"),  # recent, but nothing was announced as new
        ("2025-01 2026-07 2026-07 2026-07 2026-07", "investing"),
        ("2025-01 " * 9 + "2026-07 2026-07 2026-07 2026-07", "maintaining"),  # 4 lately, but a smaller share
        ("2025-01 2026-07", "maintaining"),
        ("2025-01 2025-01 2025-01 2025-01 2025-01", "dormant"),  # a steady rhythm, then nothing
        ("2025-01", "occasional"),  # one mention shows no rhythm to break
    ],
)  # fmt: skip
def test_state_rules(mine, expected):
    words = mine.split()
    changes = []
    for n, w in enumerate(words):
        if w == "removed":
            continue
        move, _, month = w.rpartition(":")
        last_removed = words[n + 1 :] == ["removed"]
        changes.append(
            (f"{month}-01", "removed" if last_removed else move or "improved")
        )
    # the rest of the log: ten changes before "lately" and twenty in it, so the pace has risen
    everything = sorted(
        [d for d, _ in changes] + ["2025-06-01"] * 10 + ["2026-08-01"] * 20
    )
    assert state_of(changes, everything, "2026-06-01") == expected


@pytest.mark.parametrize(
    "key, ok",
    [
        ("score.auto", True),
        ("score.auto.essay", True),
        ("score", False),
        ("marking.auto", False),
        ("score.auto.mcq.partial", False),
    ],
)
def test_feature_keys_come_from_the_tree(tmp_path, key, ok):
    s = product(tmp_path / "alpha")
    (s / "releases" / "features.tsv").write_text(
        FEATURES.replace("score.auto.mcq", key)
    )
    assert main(["releases", "check", "--subject", str(s)]) == (0 if ok else 1)


def test_an_area_is_not_both_a_feature_and_a_parent(tmp_path, capsys):
    s = product(tmp_path / "alpha")
    (s / "releases" / "features.tsv").write_text(
        FEATURES + "score.auto\tteacher\t\t\tAll marking\tmarking\n"
    )
    assert main(["releases", "check", "--subject", str(s)]) == 1
    assert "not both" in capsys.readouterr().out


def test_a_named_capability_beats_a_cross_cutting_quality(tmp_path, calls):
    s = product(tmp_path / "alpha")
    assert main(["releases", "label", "--subject", str(s)]) == 0
    cache = s / "releases" / "judgments.jsonl.gz"
    with gzip.open(cache, "rt") as f:
        rows = [json.loads(ln) for ln in f]
    for r in rows:  # the first judge files every marking line under a quality
        if r["qset"] == "log" and r["model"] == JUDGES[0]:
            for k, v in r["answers"].items():
                if k[0] == "c":
                    v["choice"] = "quality.reliability"
    with gzip.open(cache, "wt") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    got = {b["text"]: b["cap"] for b in settled(Product.load(s))[0]}
    assert got["Faster mark upload"] == "score.auto"


def test_label_never_pays_twice_and_stops_at_the_cap(tmp_path, calls):
    s = product(tmp_path / "alpha")
    args = ["releases", "label", "--subject", str(s)]
    assert main([*args, "--dry"]) == 0 and not calls
    assert main([*args, "--cap", "0"]) == 1 and not calls
    assert main(args) == 0
    sent = len(calls)
    assert sent and main(args) == 0 and len(calls) == sent
    with gzip.open(s / "releases" / "judgments.jsonl.gz", "rt") as f:
        assert len(f.readlines()) == sent


def test_build_and_cross_pages(tmp_path, calls):
    # the two-subject example portfolio of the cross tests, with a change log on alpha
    root = tmp_path / "example"
    shutil.copytree(CROSS / "fixtures" / "example", root)
    spec = importlib.util.spec_from_file_location(
        "cross_conftest", CROSS / "conftest.py"
    )
    fixtures = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixtures)
    for name, files in fixtures.PICTURES.items():
        for f in files:
            fixtures.png(root / name / f)
    product(root / "alpha")
    assert main(["releases", "label", "--subject", str(root / "alpha")]) == 0
    assert (
        main(
            [
                "releases",
                "build",
                "--subject",
                str(root / "alpha"),
                "--portfolio",
                str(root),
            ]
        )
        == 0
    )
    html = (root / "alpha" / "releases" / "releases.html").read_text()
    assert "Faster mark upload" in html and "/*DATA*/" not in html

    an = Analysis(Portfolio.load(root))
    page = an.p.site / "releases.html"
    (root / "data" / "releases-findings.md").write_text(
        "## What stands out\n\n- **Marking** moves [fastest](jobs.html)\n"
    )
    assert main(["releases", "cross", "--portfolio", str(root)]) == 0
    html = page.read_text()
    assert '<li><b>Marking</b> moves <a href="jobs.html">fastest</a></li>' in html
    assert "Gamma" not in html
    tree = (an.p.site / "tree.html").read_text()
    assert "Mark tools" in tree and "Not filed" in tree and "Automated scoring" in tree
    assert '"c": [' in tree and '"starts": [0]' in tree

    # data/tree.toml files a ref under a topic; the same ref twice is an error
    filed = root / "data" / "tree.toml"
    filed.write_text('[score.auto]\nanswers = "alpha:mcq"\n')
    *_, nodes, unfiled, stale = treepage.build(an.p)
    assert "Objective, fluency and bubble marking" in str(nodes)
    assert unfiled == ["alpha:quality.usability"] and not stale
    filed.write_text('[score.auto]\nanswers = "alpha:mcq alpha:mcq"\n')
    with pytest.raises(ReleasesError, match="filed twice"):
        treepage.build(an.p)
    filed.unlink()

    # a product outside the portfolio is picked up once it is built
    product(tmp_path / "gamma", "Gamma")
    assert main(["releases", "label", "--subject", str(tmp_path / "gamma")]) == 0
    assert (
        main(
            [
                "releases",
                "build",
                "--subject",
                str(tmp_path / "gamma"),
                "--portfolio",
                str(root),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "releases",
                "cross",
                "--portfolio",
                str(root),
                "--subjects-root",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert "Gamma" in page.read_text()

    # `cross site` keeps the page and its tab, and the site still passes its own check
    Pack(an).write()
    Site(an).write()
    assert page.is_file()
    assert cc.Checker(an, js="skip").run() == []


def test_a_line_counts_for_every_feature_it_names(tmp_path, calls):
    product(tmp_path / "alpha")
    subject = str(tmp_path / "alpha")
    assert main(["releases", "label", "--subject", subject]) == 0
    rel = tmp_path / "alpha" / "releases"
    one = graph(Product.load(tmp_path / "alpha"))
    main_of = {i: f["key"] for f in one["features"] for i in f["ids"]}
    line, mine = next((i, k) for i, k in main_of.items() if k == "score.auto.mcq")
    before = {f["key"]: len(f["ids"]) for f in one["features"]}
    (rel / "also.tsv").write_text(
        f"id\tfeature\tmove\n{line}\tquality.usability\tfixed\n{line}\t{mine}\timproved\n"
    )
    two = graph(Product.load(tmp_path / "alpha"))
    by = {f["key"]: f for f in two["features"]}
    # the second feature gains the line with its own change word; the main one is not counted twice
    assert len(by["quality.usability"]["ids"]) == before["quality.usability"] + 1
    assert (
        by["quality.usability"]["moves"][by["quality.usability"]["ids"].index(line)]
        == "fixed"
    )
    assert len(by[mine]["ids"]) == before[mine]
    (rel / "also.tsv").write_text(f"id\tfeature\tmove\n{line}\tnot.a.feature\tfixed\n")
    assert main(["releases", "check", "--subject", subject]) == 1


def test_audit_rounds_never_repeat_a_line(tmp_path, calls):
    product(tmp_path / "alpha")
    assert main(["releases", "label", "--subject", str(tmp_path / "alpha")]) == 0
    p = Product.load(tmp_path / "alpha")
    first = audit.sample(p, 1, 2)
    (p.folder / "audit").mkdir()
    (p.folder / "audit" / "round1.jsonl").write_text(
        "".join(json.dumps({"id": b["id"]}) + "\n" for b in first)
    )
    rest = audit.sample(p, 2, 30)
    assert len(first) == 2 and not {b["id"] for b in first} & {b["id"] for b in rest}
    qs = audit.requests(p, first, 1)[0].body["questions"]
    assert len(qs) == 4 and "none" in qs[f"o{first[0]['id']}"]["criteria"]
