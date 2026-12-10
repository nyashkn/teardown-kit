"""The subject loaders: what is read from a subject's own files and what portfolio.toml says about how to read them."""

from __future__ import annotations

import json

import pytest

from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.corpus import Corpus, short_title
from teardown_kit.cross.portfolio import Portfolio


def corpus(root) -> Corpus:
    return Corpus(Portfolio.load(root))


def test_claims_come_from_every_claims_directory_but_the_pre_dedup_copy(root):
    (root / "alpha/evidence/claims").mkdir()
    (root / "alpha/evidence/claims/pre.jsonl").write_text(
        json.dumps({"id": "dup-1", "quote": "x", "source_url": "https://x"}) + "\n"
    )
    (root / "alpha/evidence/claims-dropped").mkdir()
    (root / "alpha/evidence/claims-dropped/d.jsonl").write_text(
        json.dumps({"id": "dropped-1", "quote": "x", "source_url": "https://x"}) + "\n"
    )
    c = corpus(root).claims("alpha")
    assert set(c) == {"a-01", "a-02", "a-03", "ap-01"}


def test_a_claim_is_third_party_when_its_directory_says_so(root):
    c = corpus(root).claims("alpha")
    assert (
        c["ap-01"]["origin"] == "tp"
        and c["a-01"]["origin"] == "vendor"
        and c["ap-01"]["set"] == "claims-3p"
    )


def test_a_mixed_claim_set_is_decided_by_its_url(root, edit):
    (root / "beta/evidence/claims-manual").mkdir()
    (root / "beta/evidence/claims-manual/m.jsonl").write_text(
        json.dumps(
            {"id": "m-1", "quote": "ours", "source_url": "https://beta.example/x"}
        )
        + "\n"
        + json.dumps(
            {"id": "m-2", "quote": "theirs", "source_url": "https://forum.example/t"}
        )
        + "\n"
    )
    edit(
        root,
        "portfolio.toml",
        'path = "beta"',
        'path = "beta"\nclaim_vendor_urls = { claims-manual = "beta\\\\.example" }',
    )
    c = corpus(root).claims("beta")
    assert (c["m-1"]["origin"], c["m-2"]["origin"]) == ("vendor", "tp")


def test_picture_origin_is_the_first_matching_rule_and_never_a_guess(root):
    c = corpus(root)
    assert c.picture_origin("alpha", "corpus/screens-app/app1.png") == "stated"
    assert c.picture_origin("alpha", "corpus/screens-3p/tp1.png") == "tp"
    assert c.picture_origin("alpha", "corpus/screens/s1.png") == "mockup"
    with pytest.raises(ValueError, match="no origin rule for picture elsewhere/x.png"):
        c.picture_origin("alpha", "elsewhere/x.png")


def test_picture_rules_can_read_the_registry_and_the_video_lists(root, edit):
    sub = root / "alpha"
    (sub / "evidence/sources-video").mkdir()
    (sub / "evidence/sources-video/v.jsonl").write_text(
        json.dumps(
            {"url": "https://youtube.com/watch?v=ABCDEFGHIJK", "origin": "third_party"}
        )
        + "\n"
    )
    (sub / "evidence/screens-classified").mkdir()
    (sub / "evidence/screens-classified/s.jsonl").write_text(
        json.dumps({"file": "corpus/screens/x.png", "kind": "video_frame"}) + "\n"
    )
    edit(
        root,
        "portfolio.toml",
        '[[subject.picture]]\nprefix = "corpus/screens-app/"',
        '[[subject.registry]]\ndir = "evidence/screens-classified"\n[[subject.picture]]\nframe = "known"\norigin = "video"\n'
        '[[subject.picture]]\nlisted_kind = "video_frame"\norigin = "stated"\n[[subject.picture]]\nprefix = "corpus/screens-app/"',
    )
    c = corpus(root)
    assert (
        c.picture_origin("alpha", "corpus/frames/ABCDEFGHIJK-00012.jpg") == "tp"
    )  # a frame of a third-party video
    assert (
        c.picture_origin("alpha", "corpus/screens/x.png") == "stated"
    )  # listed as a video frame
    assert (
        c.picture_origin("alpha", "corpus/screens/s1.png") == "mockup"
    )  # not listed: the later rule
    edit(root, "portfolio.toml", 'frame = "known"', "frame = true")
    with pytest.raises(ValueError, match="no source list"):
        corpus(root).picture_origin(  # a frame whose video is in no list
            "alpha", "corpus/frames/ZZZZZZZZZZZ-00012.jpg"
        )


def test_patterns_are_read_from_the_file_or_derived_from_the_briefs_and_marked(root):
    c = corpus(root)
    a = c.patterns("alpha")
    assert [p["id"] for p in a] == ["P1", "P2"] and not any(p["derived"] for p in a)
    b = c.patterns("beta")
    assert [p["id"] for p in b] == ["bd-f-01", "bd-f-02"] and all(
        p["derived"] for p in b
    )
    assert b[0]["title"] == "Score as a bar"  # the bold lead without its '(shown)' tag
    assert (
        b[0]["claims"] == ["b-01"]
        and b[0]["screens"] == ["corpus/screens/s1.png"]
        and b[0]["effort"] is None
    )
    assert c.problems == []


def test_decisions_in_any_legacy_layout_become_one_shape(root):
    (root / "alpha/out/replicate/decisions.jsonl").write_text(
        json.dumps({"id": "D01", "actor": "teacher", "element": "pill", "pic": "corpus/screens/s1.png", "screen": "result", "box": [], "seen": "ui-string",
                    "what": "A pill ends each row. The colour says the band.", "why": "Outliers first.", "why_basis": "STATED", "claims": ["a-01"], "why_claims": ["a-02"],
                    "lens": "lens-a", "term": {"lens": "lens-a", "id": "t-one"}, "stamp": "THIRD-PARTY LIVE"}) + "\n"
    )  # fmt: skip
    (d,) = corpus(root).decisions("alpha")
    assert d["seen"] == "string" and d["screen"] == "corpus/screens/s1.png"
    assert d["claims"] == ["a-01", "a-02"]  # the reason's claims join the row's
    assert (
        d["lens"] == ["lens-a:t-one"] and d["stamp"] == "tp"
    )  # the row's own stamp word becomes the kit's kind
    assert d["box"] == []  # as written: no region marked stays an empty list
    assert d["title"] == "A pill ends each row"  # no title: the first sentence


def test_a_decision_without_a_title_takes_its_first_sentence_up_to_the_limit():
    assert (
        short_title(
            "A boxed score (1 / 2) with a tick ring beside it. The ring is amber for partial credit.",
            70,
        )
        == "A boxed score (1 / 2) with a tick ring beside it"
    )
    long = "word " * 30
    assert short_title(long, 40).endswith("…") and len(short_title(long, 40)) <= 40


def test_a_lens_named_short_resolves_to_the_one_file_it_prefixes(root):
    c = corpus(root)
    assert (
        c._lens_file("Lens A") == "lens-a"
        and c._lens_file("lens") == "lens-a"
        and c._lens_file("elsewhere") == "elsewhere"
    )


def test_decision_stamp_is_the_rows_own_else_its_pictures_origin(an: Analysis):
    c = an.corpus
    stamps = {d["id"]: c.decision_stamp(d) for d in c.decisions("alpha")}
    assert stamps == {
        "D01": "mockup",
        "D02": "stated",
        "D03": "stated",
        "D04": "tp",
    }  # a string-only row is the vendor's own words


def test_reviews_are_addressed_by_file_and_line(an: Analysis):
    r = an.corpus.reviews("alpha")
    assert (
        set(r) == {"play.jsonl#1", "play.jsonl#2"} and r["play.jsonl#2"]["rating"] == 2
    )
    assert an.corpus.reviews("beta") == {}


def test_a_quote_is_found_by_line_or_over_the_whole_text(an: Analysis):
    c = an.corpus
    assert c.quote_in("beta", "out/gaps.md", "no offline mode is stated") == 3
    assert (
        c.quote_in(
            "beta", "out/gaps.md", "In the pricing pages no   offline MODE is stated"
        )
        == 3
    )  # white space and case folded
    assert (
        c.quote_in("beta", "out/gaps.md", "never written") == 0
        and c.quote_in("beta", "missing.md", "x") == 0
    )


def test_a_measure_is_a_count_anyone_can_rerun(an: Analysis):
    n, total = an.refs.measure("offline")
    assert (n, total) == (
        1,
        6,
    )  # "Works without a signal" is the only match among the six claims
    assert (
        an.refs.measure_text("offline")
        == "1 of 6 claims in the two teardowns mention offline use"
    )


def test_resolved_references_carry_the_stamp_of_what_they_rest_on(an: Analysis):
    got = {
        (e["k"], e["r"]): an.refs.resolve(e)["stamp"] for j in an.jobs for e in j["ev"]
    }
    assert (
        got[("claim", "a-01")] == "stated"
        and got[("review", "play.jsonl#1")] == "tp"
        and got[("pattern", "P2")] == "read"
    )
    assert got[("decision", "D01")] == "mockup"
