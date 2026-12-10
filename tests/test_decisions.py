import yaml

from teardown_kit import decisions
from teardown_kit.contracts import Decision, LensTag, NewTerm


def lens_dir(tmp_path):
    d = tmp_path / "lenses"
    d.mkdir(exist_ok=True)
    (d / "learning-design.yml").write_text(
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
    return d


def image(tmp_path, rel="corpus/screens/a.jpg"):
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    return rel


def row(**kw):
    base = {
        "id": "D01",
        "title": "A score pill coloured by band",
        "screen": "corpus/screens/a.jpg",
        "box": [10.0, 10.0, 20.0, 5.0],
        "seen": "screen",
        "element": "colour",
        "kind": "result",
        "what": "Each row ends in a green or red pill.",
        "why": "Outliers first.",
        "why_by": "read",
        "claims": ["c1"],
        "lens": [LensTag(lens="learning-design", term="t1")],
        "actor": "teacher",
        "stage": "b1",
    }
    return Decision(**{**base, **kw})


def check(tmp_path, rows, **kw):
    kw.setdefault("result_share", None)
    return decisions.validate(
        rows,
        claim_ids={"c1"},
        terms=decisions.lens_ids(lens_dir(tmp_path)),
        root=tmp_path,
        stages={"b1"},
        **kw,
    )


def test_good_catalogue_has_no_problems(tmp_path):
    image(tmp_path)
    assert check(tmp_path, [row()]) == []


def test_loader_accepts_each_subjects_layout():
    schoolai = decisions.normalise(
        {
            "id": "D01",
            "title": "t",
            "screen": "corpus/screens/a.jpg",
            "region": [1, 2, 3, 4],
            "seen": "screen",
            "kind": "analytics",
            "element": "chart",
            "what": "w",
            "communicates": "c",
            "why": "y",
            "why_by": "stated",
            "claims": ["c1"],
            "lens": [
                {"lens": "learning-engineering", "id": "t1"},
                {
                    "lens": "learning-engineering",
                    "new": {"key": "k", "name": "N", "definition": "D"},
                },
            ],
            "actor": "teacher",
            "patterns": ["teacher:5"],
            "stage": "live-insight",
            "handoffs": [],
            "kuze": "k",
            "caveat": "",
            "stamp": "MOCK-UP",
        }
    )
    assert schoolai.box == [1, 2, 3, 4] and schoolai.why_by == "stated"
    assert schoolai.lens[0].term == "t1"
    assert schoolai.lens[1].new is not None and schoolai.lens[1].new.key == "k"

    graide = decisions.normalise(
        {
            "id": "D02",
            "title": "t",
            "lens": "learning-engineering",
            "actor": "marker",
            "screen": "feedback",
            "element": "confidence-display",
            "seen": "ui-string",
            "pic": "screens/app/x/10-page.png",
            "box": [88, 32, 10, 5],
            "what": "w",
            "why": "y",
            "why_basis": "STATED",
            "why_claims": ["c2"],
            "claims": ["c1"],
            "term": {
                "lens": "product-design-edtech",
                "id": "t2",
                "name": "n",
                "definition": "d",
            },
            "term_new": None,
            "patterns": ["P03"],
            "stage": "model-assisted-marking",
            "handoffs": [9, 10],
        }
    )
    assert graide.screen == "screens/app/x/10-page.png" and graide.seen == "string"
    assert graide.why_claims == ["c2"] and graide.lens[0].term == "t2"

    new = decisions.normalise(
        {
            "id": "D03",
            "lens": "learning-design",
            "screen": "s",
            "element": "e",
            "seen": "screen",
            "pic": "p.png",
            "box": [1, 1, 1, 1],
            "what": "w",
            "why": "y",
            "term": {"lens": "learning-design", "id": None},
            "term_new": {"name": "Outcome ring", "definition": "A ring."},
        }
    )
    assert new.lens[0].new == NewTerm(
        key="outcome-ring", name="Outcome ring", definition="A ring."
    )

    paper = decisions.normalise(
        {
            "id": "D04",
            "screen": "corpus/screens/a.jpg",
            "box": [65, 27.5, 21, 11],
            "screen_group": "Per-question review card",
            "cls": "result",
            "seen": "screen",
            "element": "score display and colour",
            "what": "A boxed score with a tick ring, amber for partial credit.",
            "why": "Sweep and stop on amber.",
            "lens": [
                {
                    "lens": "learning-engineering",
                    "term": "outcome-ring",
                    "name": "Outcome ring",
                    "definition": "A ring.",
                    "new": True,
                },
                {"lens": "learning-science", "term": "t9", "new": False},
            ],
            "actor": "teacher",
            "stage": "automated-marking",
        }
    )
    assert paper.kind == "result" and paper.title.startswith("A boxed score")
    assert paper.lens[0].new is not None and paper.lens[0].new.key == "outcome-ring"
    assert paper.lens[1].term == "t9"


def test_a_screen_not_on_disk_fails(tmp_path):
    assert any("not on disk" in p for p in check(tmp_path, [row()]))


def test_a_claim_and_a_lens_term_must_exist(tmp_path):
    image(tmp_path)
    bad = check(tmp_path, [row(claims=["nope"])])
    assert any("claim nope" in p for p in bad)
    bad = check(tmp_path, [row(lens=[LensTag(lens="learning-design", term="missing")])])
    assert any("learning-design/missing" in p for p in bad)


def test_a_stated_reason_needs_a_claim(tmp_path):
    image(tmp_path)
    assert any(
        "stated reason" in p for p in check(tmp_path, [row(why_by="stated", claims=[])])
    )


def test_a_box_outside_the_image_fails(tmp_path):
    image(tmp_path)
    assert any(
        "outside the image" in p for p in check(tmp_path, [row(box=[90, 90, 20, 5])])
    )


def test_a_string_row_has_no_box_and_cites_its_claim(tmp_path):
    s = row(seen="string", box=None, claims=["c1"])
    assert check(tmp_path, [s]) == []
    assert any("carries a box" in p for p in check(tmp_path, [row(seen="string")]))
    assert any(
        "string-only" in p
        for p in check(tmp_path, [row(seen="string", box=None, claims=[])])
    )


def test_a_new_term_needs_a_definition_and_must_not_duplicate_one(tmp_path):
    image(tmp_path)
    assert any(
        "new term needs" in p
        for p in check(
            tmp_path,
            [
                row(
                    lens=[
                        LensTag(
                            lens="learning-design",
                            new=NewTerm(key="k", name="N", definition=""),
                        )
                    ]
                )
            ],
        )
    )
    assert any(
        "already a term" in p
        for p in check(
            tmp_path,
            [
                row(
                    lens=[
                        LensTag(
                            lens="learning-design",
                            new=NewTerm(key="t1", name="N", definition="D"),
                        )
                    ]
                )
            ],
        )
    )


def test_a_string_row_may_cite_its_stated_reason_or_its_file(tmp_path):
    assert (
        check(tmp_path, [row(seen="string", box=None, claims=[], why_claims=["c1"])])
        == []
    )
    assert (
        check(tmp_path, [row(seen="string", box=None, claims=[], source="facts.json")])
        == []
    )


def test_a_legacy_short_lens_name_resolves_when_it_prefixes_one_file(tmp_path):
    image(tmp_path)
    assert check(tmp_path, [row(lens=[LensTag(lens="learning-desi", term="t1")])]) == []


def test_ids_must_run_in_order_and_the_result_share_is_a_gate(tmp_path):
    image(tmp_path)
    assert any("D01" in p for p in check(tmp_path, [row(id="D02")]))
    rows = [row(id="D01"), row(id="D02", kind="pricing")]
    bad = check(tmp_path, rows, result_share=0.9)
    assert any("result" in p for p in bad)
