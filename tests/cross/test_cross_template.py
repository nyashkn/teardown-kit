"""What ships with the cross comparison: the shared stamp styling, no subject in the kit's code, and the scaffold `cross init` renders."""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from teardown_kit.cli import main
from teardown_kit.cross import cli as cross_cli
from teardown_kit.cross import weights as wt

KIT = Path(__file__).resolve().parents[2]
ASSETS = KIT / "src/teardown_kit/site_assets"


def rules(css: str, selectors: list[str]) -> dict[str, str]:
    out = {}
    for sel in selectors:
        m = re.search(rf"(?m)^{re.escape(sel)} \{{\n(.*?)\n\}}", css, re.DOTALL)
        assert m, f"{sel} is not a rule of the stylesheet"
        out[sel] = m[1]
    return out


def test_the_cross_pages_style_a_stamp_exactly_as_a_subjects_pages_do():
    """A stamp reads the same on both sites; a change to one stylesheet's stamp must reach the other."""
    sel = [".stamp", ".stamp::before", *[f".s-{k}" for k in ("stated", "mockup", "tp", "read")], ".s-mockup::before", ".s-tp::before", ".s-read::before"]  # fmt: skip
    kit = rules((ASSETS / "page.css").read_text(), sel)
    cross = rules((ASSETS / "cross/page.css").read_text(), sel)
    assert kit == cross


def test_the_stamp_check_notices_a_stylesheet_that_drifted():
    css = (ASSETS / "cross/page.css").read_text()
    drifted = css.replace("--s-bg: #ffd23f;", "--s-bg: #ffd23e;", 1)
    assert drifted != css
    sel = [".s-tp"]
    assert rules(css, sel) != rules(drifted, sel)


BANNED = re.compile(r"schoolai|examai|graide|smart[ _-]?paper|kuze", re.IGNORECASE)


def test_nothing_the_kit_ships_for_a_comparison_names_a_subject_or_a_client():
    """Subjects, products, weights and backlog rows are data in the portfolio's folder, never in the kit."""
    hits = [
        str(f.relative_to(KIT))
        for root in (
            KIT / "src/teardown_kit/cross",
            ASSETS / "cross",
            KIT / "template-cross",
        )
        for f in root.rglob("*")
        if f.is_file()
        and f.suffix in {".py", ".js", ".css", ".toml", ".jinja", ".md", ".yml"}
        and BANNED.search(f.read_text())
    ]
    assert hits == []


def copier() -> list[str] | None:
    if shutil.which("copier"):
        return ["copier"]
    if shutil.which("uvx") and (
        subprocess.run(
            ["uvx", "--offline", "copier", "--version"],
            capture_output=True,
            check=False,
        ).returncode
        == 0
    ):
        return ["uvx", "--offline", "copier"]
    return None


@pytest.fixture(scope="module")
def scaffold(tmp_path_factory) -> Path:
    cmd = copier()
    if cmd is None:
        pytest.skip(
            "copier is not on PATH and not in the uv cache: `teardown-kit cross init` needs it"
        )
    dst = tmp_path_factory.mktemp("scaffold") / "tpl"
    subprocess.run(
        [
            *cmd,
            "copy",
            "--trust",
            "--defaults",
            "-d",
            "portfolio_name=Two Teardowns",
            "-d",
            "product_name=Acme",
            str(KIT / "template-cross"),
            str(dst),
        ],
        check=True,
        capture_output=True,
    )
    return dst


def test_the_scaffold_has_every_file_of_the_authoring_contract(scaffold):
    files = {str(f.relative_to(scaffold)) for f in scaffold.rglob("*") if f.is_file()}
    assert {
        "portfolio.toml",
        "justfile",
        "AGENTS.md",
        "README.md",
        "pyproject.toml",
        "docs/authoring.md",
        "docs/friction-log.md",
        *[f"data/{n}.toml" for n in ("weights", "jobs", "grid", "backlog", "whitespace", "presets", "findings")],
    } <= files  # fmt: skip
    assert not [f for f in files if f.endswith(".jinja")]
    assert "Two Teardowns" in (scaffold / "portfolio.toml").read_text()
    assert 'product_name = "Acme"' in (scaffold / "portfolio.toml").read_text()


def test_the_shipped_rubric_is_a_valid_weights_file_in_the_readers_words(scaffold):
    text = (scaffold / "data/weights.toml").read_text()
    w = tomllib.loads(text)
    wt.check(
        w, w, set(), ["alpha", "beta"], []
    )  # the kit's own check accepts the defaults
    with pytest.raises(wt.WeightsError, match="pain_share"):
        wt.check(
            {**w, "job": {**w["job"], "pain_share": 2}}, w, set(), ["alpha", "beta"], []
        )
    assert w["filter"]["products"] == []  # every subject of the portfolio
    assert w["job"]["r_rubric"]["3"] == "core to Acme"


def test_every_data_file_parses_and_a_fresh_scaffold_stops_at_its_missing_subjects(
    scaffold, capsys
):
    for f in [scaffold / "portfolio.toml", *(scaffold / "data").glob("*.toml")]:
        tomllib.loads(f.read_text())
    assert main(["cross", "check", "--portfolio", str(scaffold)]) == 1
    assert "at least two [[subject]]" in capsys.readouterr().out


def test_every_recipe_of_the_scaffolds_justfile_is_a_command_the_kit_accepts(scaffold):
    ap = argparse.ArgumentParser()
    cross_cli.register(ap.add_subparsers(dest="cmd"))
    lines = [
        ln.strip().removeprefix("{{ tk }} ")
        for ln in (scaffold / "justfile").read_text().splitlines()
        if ln.strip().startswith("{{ tk }} cross ")
    ]
    assert len(lines) >= 7
    for ln in lines:
        argv = ln.replace("{{ file }}", "w.toml").replace("{{ id }}", "fast").split()
        ap.parse_args(argv)  # an unknown subcommand or flag exits 2
    assert any("--print" in ln for ln in lines)


def test_the_scaffolds_justfile_lists_with_just(scaffold):
    just = shutil.which("just")
    if just is None:
        pytest.skip("just is not on PATH")
    out = subprocess.run(
        [just, "--list"], cwd=scaffold, capture_output=True, text=True, check=True
    ).stdout
    assert all(r in out for r in ("score", "pack", "site", "check", "selftest"))
