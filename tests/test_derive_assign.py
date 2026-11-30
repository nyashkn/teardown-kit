import json

import pytest

from teardown_kit import cli, runner
from teardown_kit.contracts import Assignment, Block, Claim
from teardown_kit.dedupe import dedupe
from teardown_kit.providers import _claude_cli as cc
from teardown_kit.providers import claude_assign as ca
from teardown_kit.providers import claude_derive as cd

AXIS = "the stage of the decision"


def claim(i, code="code", quote="q", url="https://x/a", file="a.md"):
    return Claim(
        id=i, subject="S", open_code=code, quote=quote, source_url=url, source_file=file
    )


def blocks_json(n=8, extra=None):
    return {
        "axis_holds": True,
        "axis": AXIS,
        "evidence": "ok",
        "off_axis_share": 0.1,
        "blocks": [
            {
                "id": f"B{i}",
                "name": f"stage {i}",
                "position": f"p{i}",
                "definition": f"d{i}",
            }
            for i in range(n)
        ]
        + (extra or []),
    }


def stub(tmp_path, replies):
    """A fake 'claude' that logs each prompt it gets and prints the next reply (last one repeats)."""
    (tmp_path / "replies.json").write_text(json.dumps(replies))
    s = tmp_path / "claude"
    s.write_text(
        "#!/usr/bin/env python3\nimport sys,json,os\n"
        f"d={str(tmp_path)!r}\n"
        "p=sys.stdin.read()\n"
        "n=len(os.listdir(d+'/prompts')) if os.path.isdir(d+'/prompts') else 0\n"
        "os.makedirs(d+'/prompts',exist_ok=True)\n"
        "open(d+f'/prompts/{n}.txt','w').write(p)\n"
        "r=json.load(open(d+'/replies.json'))\n"
        "print(json.dumps({'is_error':False,'result':json.dumps(r[min(n,len(r)-1)])}))\n"
    )
    s.chmod(0o755)
    return str(s)


def prompts(tmp_path):
    d = tmp_path / "prompts"
    return [(d / f"{i}.txt").read_text() for i in range(len(list(d.iterdir())))]


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(cc, "_sleep", lambda s: None)


def test_dedupe_prefers_non_llms_full_and_records_what_was_folded():
    cs = [
        claim(
            "full-1",
            "a",
            "The  Banner!",
            "https://x/llms-full.txt",
            "corpus/raw/llmsfull0001.md",
        ),
        claim("p1-1", "b", "the banner", "https://x/home", "corpus/raw/p1.md"),
        claim("p2-1", "c", "THE BANNER.", "https://x/about", "corpus/raw/p2.md"),
        claim("p2-2", "d", "unique", "https://x/about", "corpus/raw/p2.md"),
    ]
    kept, dups = dedupe(cs)
    assert [c.id for c in kept] == ["p1-1", "p2-2"]
    (d,) = dups
    assert d["n"] == 3 and d["dropped_ids"] == ["full-1", "p2-1"]
    assert d["also_in"] == ["https://x/about", "https://x/llms-full.txt"]
    assert len(kept) + sum(len(d["dropped_ids"]) for d in dups) == len(cs)


def test_derive_sees_only_open_codes_and_writes_sidecar(tmp_path):
    cs = [
        claim("1", "ingests registry data", "SECRET QUOTE"),
        claim("2", "ingests registry data"),
        claim("3", "scores risk"),
    ]
    meta = tmp_path / "out" / "axis.json"
    bs = cd.claude_derive(
        cs,
        {
            "bin": stub(tmp_path, [blocks_json()]),
            "axis": AXIS,
            "subject": "S",
            "meta": str(meta),
        },
    )
    (p,) = prompts(tmp_path)
    assert (
        "SECRET QUOTE" not in p and p.count("ingests registry data") == 1 and AXIS in p
    )
    assert [b.id for b in bs] == [f"b{i}" for i in range(8)] and bs[
        0
    ].position == "01 p0"
    m = json.loads(meta.read_text())
    assert (
        m["axis_holds"] is True
        and m["blocks"][0]["definition"] == "d0"
        and m["n_codes"] == 2
    )


def test_derive_reports_better_axis_instead_of_forcing(tmp_path):
    r = blocks_json() | {"axis_holds": False, "axis": "a better axis"}
    meta = tmp_path / "axis.json"
    cd.claude_derive(
        [claim("1")], {"bin": stub(tmp_path, [r]), "axis": AXIS, "meta": str(meta)}
    )
    m = json.loads(meta.read_text())
    assert (
        m["axis_holds"] is False
        and m["axis"] == "a better axis"
        and m["axis_provisional"] == AXIS
    )


def test_derive_rejects_catch_all_and_wrong_count_then_recovers(tmp_path):
    bad = blocks_json(
        8, [{"id": "x", "name": "Other things", "position": "p", "definition": "d"}]
    )
    few = blocks_json(3)
    bs = cd.claude_derive(
        [claim("1")], {"bin": stub(tmp_path, [bad, few, blocks_json()]), "axis": AXIS}
    )
    assert len(bs) == 8 and len(prompts(tmp_path)) == 3
    assert "rejected" in prompts(tmp_path)[1] and "catch-all" in prompts(tmp_path)[1]
    with pytest.raises(RuntimeError, match="no valid block set"):
        cd.claude_derive(
            [claim("1")],
            {"bin": stub(tmp_path / "..", [few]), "axis": AXIS, "attempts": 2},
        )


def test_derive_batches_then_merges_when_codes_exceed_max_chars(tmp_path):
    cs = [claim(str(i), f"code number {i:03d}") for i in range(40)]
    cd.claude_derive(
        cs, {"bin": stub(tmp_path, [blocks_json()]), "axis": AXIS, "max_chars": 300}
    )
    ps = prompts(tmp_path)
    assert len(ps) > 2 and "Candidate sets" in ps[-1]
    assert (
        sum(p.count("code number") for p in ps[:-1]) == 40
    )  # every code was in exactly one batch


def test_derive_without_axis_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="axis"):
        cd.claude_derive([claim("1")], {"subject_file": str(tmp_path / "none.yml")})


def blocks_dir(tmp_path):
    d = tmp_path / "blocks"
    d.mkdir()
    bs = [Block(id=f"b{i}", name=f"stage {i}", position=f"{i:02d} p") for i in range(8)]
    (d / "all.jsonl").write_text("".join(b.model_dump_json() + "\n" for b in bs))
    (d / "axis.json").write_text(
        json.dumps(
            {
                "axis": AXIS,
                "blocks": [{"id": b.id, "definition": f"DEF-{b.id}"} for b in bs],
            }
        )
    )
    return d


def test_assign_chunks_id_only_unmapped_and_retries_skipped(tmp_path):
    cs = [claim(f"c{i}", f"code {i}", f"quote {i}") for i in range(5)]
    first = [
        {"n": 1, "block": "b0", "conf": 0.9},
        {"n": 2, "block": "nope", "conf": 1},
        {"n": 3, "block": "unmapped"},
        {"n": 5, "block": "b7", "conf": 7},
    ]
    second = [
        {"n": 4, "block": "b3", "conf": 0.5},
        {"n": 2, "block": "b1", "conf": 0.4},
    ]
    out = ca.claude_assign(
        cs,
        {
            "bin": stub(tmp_path, [first, second]),
            "blocks": str(blocks_dir(tmp_path)),
            "chunk": 10,
            "chunk_workers": 1,
        },
    )
    got = {a.claim_id: (a.block_id, a.confidence) for a in out}
    assert got == {
        "c0": ("b0", 0.9),
        "c1": ("b1", 0.4),
        "c2": ("unmapped", 0.0),
        "c3": ("b3", 0.5),
        "c4": ("b7", 1.0),
    }
    p0, p1 = prompts(tmp_path)
    assert "DEF-b0" in p0 and AXIS in p0 and "[5] code 4" in p0
    assert (
        "[1]" not in p1 and "[2]" in p1 and "[4]" in p1
    )  # second pass asks only for the skipped (n=2 was invalid)


def test_assign_splits_into_chunks(tmp_path):
    cs = [claim(f"c{i}") for i in range(7)]
    rep = [{"n": i, "block": "b0", "conf": 1} for i in range(1, 4)]
    out = ca.claude_assign(
        cs,
        {
            "bin": stub(tmp_path, [rep]),
            "blocks": str(blocks_dir(tmp_path)),
            "chunk": 3,
            "chunk_workers": 1,
        },
    )
    assert len(prompts(tmp_path)) == 3 and len(out) == 7  # 3 chunks, one call each


def write_dir(d, recs):
    d.mkdir()
    (d / "all.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in recs))
    return d


def test_gate_cli_passes_good_and_fails_unmapped(tmp_path, capsys):
    cs = [claim(f"c{i}-{j}") for i in range(8) for j in range(4)]
    bs = [Block(id=f"b{i}", name=f"stage {i}", position=str(i)) for i in range(8)]
    asg = [Assignment(claim_id=c.id, block_id="b" + c.id[1]) for c in cs]
    args = lambda a: [
        "gate",
        "mece",
        "--claims",
        str(tmp_path / "c"),
        "--blocks",
        str(tmp_path / "b"),
        "--assign",
        str(a),
    ]
    write_dir(tmp_path / "c", cs)
    write_dir(tmp_path / "b", bs)
    assert cli.main(args(write_dir(tmp_path / "a1", asg))) == 0
    assert "PASS" in capsys.readouterr().out
    bad = [
        a.model_copy(update={"block_id": "unmapped"}) if a.claim_id == "c0-0" else a
        for a in asg
    ]
    assert cli.main(args(write_dir(tmp_path / "a2", bad))) == 1
    assert "unknown blocks ['unmapped']" in capsys.readouterr().out


def test_gate_exclude_unmapped_is_explicit_and_keeps_the_claims(tmp_path, capsys):
    cs = [claim(f"c{i}-{j}") for i in range(8) for j in range(4)] + [claim("off-1")]
    bs = [Block(id=f"b{i}", name=f"stage {i}", position=str(i)) for i in range(8)]
    asg = [
        Assignment(
            claim_id=c.id, block_id="b" + c.id[1] if c.id[0] == "c" else "unmapped"
        )
        for c in cs
    ]
    for n, r in (("c", cs), ("b", bs), ("a", asg)):
        write_dir(tmp_path / n, r)
    argv = [
        "gate",
        "mece",
        "--claims",
        str(tmp_path / "c"),
        "--blocks",
        str(tmp_path / "b"),
        "--assign",
        str(tmp_path / "a"),
    ]
    assert cli.main(argv) == 1
    assert cli.main([*argv, "--exclude-unmapped", str(tmp_path / "off")]) == 0
    assert "excluded 1 of 33" in capsys.readouterr().out
    assert [c.id for c in runner.read_records(tmp_path / "off", Claim)] == ["off-1"]


def test_dedupe_cli_writes_kept_and_sidecar(tmp_path):
    cs = [
        claim("1", quote="Same."),
        claim("2", quote="same"),
        claim("3", quote="other one"),
    ]
    write_dir(tmp_path / "in", cs)
    assert (
        cli.main(
            ["dedupe", "--in", str(tmp_path / "in"), "--out", str(tmp_path / "out")]
        )
        == 0
    )
    assert runner.verify(tmp_path / "out", Claim) == 2
    side = [
        json.loads(line)
        for line in (tmp_path / "out.dups.jsonl").read_text().splitlines()
    ]
    assert side[0]["dropped_ids"] == ["2"]
