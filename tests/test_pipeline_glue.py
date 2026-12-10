import json

import yaml

from teardown_kit import cli, dedupe, gates, reviews
from teardown_kit.contracts import Assignment, Block, Claim, Review, Screen


def test_merge_screens_folds_by_sha_and_keeps_gaps_apart():
    recs = [
        Screen(id="a", url="u", file="f1", kind="web_page", sha256="s1"),
        Screen(id="b", url="u", file="f2", kind="web_page", sha256="s1"),
        Screen(id="c", url="u", file="", kind="web_page", sha256="", gap="blocked"),
    ]
    kept, folded, gaps = dedupe.screens(recs)
    assert [s.id for s in kept] == ["a"] and folded[0]["dropped_id"] == "b"
    assert [g.id for g in gaps] == ["c"]


def test_evidence_report_gates_every_claim_set_including_video(tmp_path):
    ev = tmp_path / "evidence"
    (ev / "blocks").mkdir(parents=True)
    (ev / "assign").mkdir()
    (ev / "claims-dedup").mkdir()
    (ev / "claims-ui-strings").mkdir()
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus/a.md").write_text(
        "The product shows a class dashboard and a score."
    )
    blocks = [Block(id=f"b{i}", name=f"block {i}", position=str(i)) for i in range(8)]
    (ev / "blocks/all.jsonl").write_text(
        "".join(b.model_dump_json() + "\n" for b in blocks)
    )
    good = [
        c
        for i, b in enumerate(blocks)
        for c in (
            Claim(
                id=f"c{i}-{j}",
                subject="A",
                open_code="o",
                quote="a class dashboard",
                source_url="u",
                source_file="corpus/a.md",
            )
            for j in range(3)
        )
    ]
    (ev / "claims-dedup/all.jsonl").write_text(
        "".join(c.model_dump_json() + "\n" for c in good)
    )
    (ev / "claims-ui-strings/all.jsonl").write_text(
        Claim(
            id="v1",
            subject="A",
            open_code="o",
            quote="a fabricated figure 99%",
            source_url="yt",
            source_file="corpus/a.md",
        ).model_dump_json()
        + "\n"
    )
    asg = [
        Assignment(claim_id=c.id, block_id=c.id.split("-")[0].replace("c", "b"))
        for c in good
    ]
    asg.append(Assignment(claim_id="v1", block_id="b0"))
    (ev / "assign/all.jsonl").write_text(
        "".join(a.model_dump_json() + "\n" for a in asg)
    )
    rep = gates.evidence_report(ev)
    assert rep["mece"]["ok"], rep["mece"]["fails"]
    assert rep["grounded_quotes"]["ungrounded"] == 1
    assert rep["grounded_quotes"]["ids"] == ["v1"]


def test_reviews_load_reads_one_out_dir_per_store(tmp_path):
    for store in ("itunes", "play"):
        d = tmp_path / "reviews-3p" / store
        d.mkdir(parents=True)
        (d / "all.jsonl").write_text(
            Review(
                id=store,
                source="app_store" if store == "itunes" else "google_play",
                app="x",
            ).model_dump_json()
            + "\n"
        )
    assert [r.id for r in reviews.load(tmp_path / "reviews-3p")] == ["itunes", "play"]


def test_cli_merge_seeds_applies_the_subject_rules(tmp_path):
    (tmp_path / "subject.yml").write_text(
        yaml.safe_dump(
            {
                "seeds": ["https://x.test/blog/a", "https://x.test/product"],
                "harvest": {"exclude": ["^/blog"]},
            }
        )
    )
    (tmp_path / "evidence/seeds").mkdir(parents=True)
    (tmp_path / "evidence/discover").mkdir()
    assert (
        cli.main(
            [
                "merge-seeds",
                "--subject",
                str(tmp_path / "subject.yml"),
                "--evidence",
                str(tmp_path / "evidence"),
            ]
        )
        == 0
    )
    seeds = [
        json.loads(ln)
        for ln in (tmp_path / "evidence/harvest-in/seeds.jsonl")
        .read_text()
        .splitlines()
    ]
    assert [s["url"] for s in seeds] == ["https://x.test/product"]


def test_cli_decisions_validate_passes_a_good_catalogue_and_fails_a_bad_claim(tmp_path):
    (tmp_path / "lenses").mkdir()
    (tmp_path / "lenses/learning-design.yml").write_text(
        yaml.safe_dump(
            {
                "lens": "learning-design",
                "title": "Learning design",
                "terms": [
                    {"id": "t1", "name": "Task-level feedback", "definition": "x"}
                ],
            }
        )
    )
    (tmp_path / "corpus/screens").mkdir(parents=True)
    (tmp_path / "corpus/screens/a.jpg").write_bytes(b"x")
    (tmp_path / "evidence/blocks").mkdir(parents=True)
    (tmp_path / "evidence/blocks/all.jsonl").write_text(
        Block(id="b1", name="Use", position="1").model_dump_json() + "\n"
    )
    (tmp_path / "evidence/claims-dedup").mkdir()
    (tmp_path / "evidence/claims-dedup/all.jsonl").write_text(
        Claim(
            id="c1",
            subject="A",
            open_code="o",
            quote="q",
            source_url="u",
            source_file="f",
        ).model_dump_json()
        + "\n"
    )
    (tmp_path / "out/replicate").mkdir(parents=True)
    row = {
        "id": "D01",
        "title": "t",
        "screen": "corpus/screens/a.jpg",
        "box": [1, 1, 5, 5],
        "seen": "screen",
        "element": "colour",
        "kind": "result",
        "what": "w",
        "why": "y",
        "why_by": "read",
        "claims": ["c1"],
        "lens": [{"lens": "learning-design", "term": "t1"}],
        "stage": "b1",
    }
    f = tmp_path / "out/replicate/decisions.jsonl"
    f.write_text(json.dumps(row) + "\n")
    args = [
        "decisions",
        "validate",
        "--in",
        str(f),
        "--claims",
        str(tmp_path / "evidence"),
        "--lenses",
        str(tmp_path / "lenses"),
        "--root",
        str(tmp_path),
    ]
    assert cli.main(args) == 0
    f.write_text(json.dumps({**row, "claims": ["nope"]}) + "\n")
    assert cli.main(args) == 1
