from teardown_kit import briefs, flows
from teardown_kit.contracts import Assignment, Block, Claim, Screen

BLOCKS = {
    "onboarding": Block(id="onboarding", name="Onboarding", position="1"),
    "use": Block(id="use", name="Use", position="2"),
}
CLAIMS = [
    Claim(
        id="c1",
        subject="A",
        open_code="o",
        quote="q",
        source_url="https://a.test",
        source_file="f",
    ),
    Claim(
        id="c2",
        subject="A",
        open_code="o",
        quote="q",
        source_url="https://b.test",
        source_file="f",
    ),
    Claim(
        id="tp1",
        subject="A",
        open_code="o",
        quote="q",
        source_url="https://youtu.be/x",
        source_file="f",
    ),
]
ASG = [
    Assignment(claim_id="c1", block_id="onboarding"),
    Assignment(claim_id="c2", block_id="use"),
]
SCREENS = [
    Screen(
        id="s1",
        url="https://a.test",
        file="corpus/screens/a.jpg",
        kind="web_page",
        sha256="1",
        block_id="onboarding",
    ),
    Screen(
        id="s2",
        url="https://a.test",
        file="corpus/screens/b.jpg",
        kind="web_page",
        sha256="2",
        block_id="use",
    ),
    Screen(
        id="s3",
        url="https://a.test",
        file="corpus/screens/c.jpg",
        kind="web_page",
        sha256="3",
        gap="blocked",
    ),
]
FRAMES = [
    Screen(
        id="f1",
        url="https://youtu.be/x&t=4s",
        file="corpus/screens/f1.jpg",
        kind="video_frame",
        sha256="4",
        source_video="https://youtu.be/x",
        t_seconds=4,
    ),
]
VIDEOS = ["https://youtu.be/x"]
ORIGINS = {"https://youtu.be/x": "third_party"}


def test_flows_take_only_their_blocks_screens_and_videos():
    f = flows.build(
        "onboarding",
        {"onboarding": BLOCKS["onboarding"]},
        CLAIMS,
        ASG,
        SCREENS,
        FRAMES,
        VIDEOS,
        ORIGINS,
    )
    assert [c["id"] for c in f["claims"]] == ["c1"] and f["claims"][0][
        "block"
    ] == "onboarding"
    assert [s["id"] for s in f["screens"]] == ["s1"]  # s2 is another block, s3 is a gap
    assert [(x["id"], x["origin"]) for x in f["frames"]] == [("f1", "third_party")]
    assert [c["id"] for c in f["video_claims"]] == ["tp1"]


def brief(
    screens=("corpus/screens/a.jpg",), claims=("c1",), third=("tp1",), counts=None
):
    body = [
        f"evidence_claims: {counts[0] if counts else len(claims) + len(third)}",
        f"evidence_screens: {counts[1] if counts else len(screens)}",
        "",
    ]
    body += ["## TL;DR", " ".join(f"[c:{c}]" for c in claims), " ".join(screens), ""]
    body += [
        "## The journey, step by step",
        "## UX design choices worth copying or avoiding",
        "## Cross-flow handoffs",
        "## Not visible",
        "",
    ]
    body += [briefs.HEAD, " ".join(f"[c:{c}]" for c in third), ""]
    return "\n".join(body)


def check(tmp_path, text, min_screens=1):
    (tmp_path / "corpus/screens").mkdir(parents=True, exist_ok=True)
    for n in ("a.jpg", "b.jpg", "f1.jpg"):
        (tmp_path / "corpus/screens" / n).write_bytes(b"x")
    f = flows.build(
        "onboarding",
        {"onboarding": BLOCKS["onboarding"]},
        CLAIMS,
        ASG,
        SCREENS,
        FRAMES,
        VIDEOS,
        ORIGINS,
    )
    return briefs.check(
        text,
        claim_ids={c.id for c in CLAIMS},
        flow=f,
        root=tmp_path,
        min_screens=min_screens,
    )


def test_a_good_brief_passes(tmp_path):
    assert check(tmp_path, brief()) == []


def test_an_unknown_claim_fails(tmp_path):
    assert any(
        "unknown claim id c9" in p for p in check(tmp_path, brief(claims=("c9",)))
    )


def test_a_screen_outside_the_flow_fails(tmp_path):
    assert any(
        "not a candidate" in p
        for p in check(tmp_path, brief(screens=("corpus/screens/b.jpg",)))
    )


def test_a_screen_not_on_disk_fails(tmp_path):
    assert any(
        "not on disk" in p
        for p in check(tmp_path, brief(screens=("corpus/screens/zzz.jpg",)))
    )


def test_third_party_material_sits_only_under_its_heading(tmp_path):
    text = brief().replace("[c:tp1]", "", 1)  # tp1 above the heading as well as below
    text = text.replace("## TL;DR", "## TL;DR\n[c:tp1]", 1)
    assert any("third-party claim outside" in p for p in check(tmp_path, text))


def test_a_vendor_claim_inside_the_third_party_section_fails(tmp_path):
    assert any("vendor item inside" in p for p in check(tmp_path, brief(third=("c1",))))


def test_the_front_matter_counts_must_match_the_body(tmp_path):
    assert any(
        "evidence_claims says 9" in p for p in check(tmp_path, brief(counts=(9, 1)))
    )


def test_a_missing_section_fails(tmp_path):
    text = brief().replace("## Not visible", "")
    assert any("missing section ## Not visible" in p for p in check(tmp_path, text))
