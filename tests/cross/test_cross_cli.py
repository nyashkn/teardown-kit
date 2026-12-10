"""`teardown-kit cross`: what each command writes, when it refuses to, and what exit code says so."""

from __future__ import annotations

import json

import pytest

from teardown_kit.cli import main


def run(root, *args) -> int:
    return main(["cross", args[0], "--portfolio", str(root), *args[1:]])


def test_score_writes_the_default_ranking_and_check_notices_a_stale_file(
    root, edit, capsys
):
    assert run(root, "score") == 0
    shown = capsys.readouterr().out
    assert "wrote" in shown and "B1" in shown and "25.5" in shown
    assert run(root, "score", "--check") == 0
    # a hand edit of the backlog file must not pass for the recomputation
    edit(root, "out/backlog.jsonl", '"value": 25.5', '"value": 26.5')
    assert run(root, "score", "--check") == 1
    assert "DIFFERS" in capsys.readouterr().out


def test_other_weights_only_read_and_never_touch_the_default_outputs(
    root, capsys, tmp_path
):
    assert run(root, "score") == 0
    before = (root / "out/backlog.jsonl").read_text()
    other = tmp_path / "w.toml"
    other.write_text("[item]\ne_exponent = 0\n")
    capsys.readouterr()
    # without --print the weights file would silently replace the default outputs: refused
    assert run(root, "score", "--weights", str(other)) == 2
    assert "add --print" in capsys.readouterr().out
    assert run(root, "score", "--weights", str(other), "--print", "--json") == 0
    rows = json.loads(capsys.readouterr().out)
    # evidence strength switched off: value is J x C, so B1 (E 4 under the defaults) loses its multiplier
    assert next(r for r in rows if r["id"] == "B1")["value"] < 25.5
    assert (root / "out/backlog.jsonl").read_text() == before


def test_a_preset_ranks_like_the_weights_it_names(root, capsys):
    assert run(root, "score", "--preset", "fast", "--print", "--json") == 0
    by_preset = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in by_preset] and by_preset[0]["rank"] == 1
    assert run(root, "score", "--preset", "nope", "--print") == 1
    assert "nope" in capsys.readouterr().out


def test_printing_ranks_under_the_default_weights_and_writes_nothing(root, capsys):
    assert run(root, "score", "--print", "--top", "2") == 0
    shown = capsys.readouterr().out
    assert "B1" in shown and "B3" not in shown  # --top cuts the table
    assert not (root / "out").exists()


def test_decision_types_rank_by_value(root, capsys):
    assert run(root, "score", "--types", "--json") == 0
    rows = json.loads(capsys.readouterr().out)
    values = [r["value"] for r in rows]
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))
    assert values == sorted(values, reverse=True) and rows[0]["id"].startswith("T")
    assert not (root / "out").exists()


@pytest.mark.parametrize("cmd", ["score", "pack", "site"])
def test_a_judgement_file_with_a_problem_stops_every_writer_before_it_writes(
    root, edit, capsys, cmd
):
    edit(root, "data/grid.toml", 'ids = ["D02"]', 'ids = ["D99"]')
    assert run(root, cmd) == 1
    shown = capsys.readouterr().out
    assert "nothing was written" in shown and "D99" in shown
    assert not (root / "out").exists() and not (root / "docs").exists()


def test_check_lists_the_data_problems_and_exits_one(root, edit, capsys):
    edit(root, "data/grid.toml", 'ids = ["D02"]', 'ids = ["D99"]')
    assert run(root, "check", "--skip-parity") == 1
    assert "D99" in capsys.readouterr().out


def test_check_needs_the_pack_and_the_site_and_passes_once_both_are_built(root, capsys):
    assert run(root, "check", "--skip-parity") == 1  # nothing built yet
    capsys.readouterr()
    assert run(root, "pack") == 0 and run(root, "site") == 0
    shown = capsys.readouterr().out
    assert "3 backlog rows" in shown and "index.html" in shown
    assert run(root, "check", "--skip-parity") == 0
    shown = capsys.readouterr().out
    assert "site ok: 3 jobs, 4 types, 3 backlog rows" in shown
    assert "parity gate SKIPPED" in shown  # a check that left a gate out says so


def test_a_portfolio_that_cannot_be_read_is_a_message_not_a_traceback(tmp_path, capsys):
    (tmp_path / "portfolio.toml").write_text("[portfolio]\ntitle = 'x'\n")
    assert run(tmp_path, "score") == 1
    assert "at least two" in capsys.readouterr().out
    assert run(tmp_path / "nowhere", "check") == 1


def test_a_weights_file_with_an_unknown_key_is_refused(root, tmp_path, capsys):
    bad = tmp_path / "w.toml"
    bad.write_text("[item]\nbreadth_bonuss = 1\n")
    assert run(root, "score", "--weights", str(bad), "--print") == 1
    assert "breadth_bonuss" in capsys.readouterr().out


def test_init_says_what_is_missing_when_copier_is_not_there(monkeypatch, tmp_path, capsys):  # fmt: skip
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert main(["cross", "init", str(tmp_path / "x"), "--name", "X"]) == 1
    assert "copier is needed" in capsys.readouterr().out
