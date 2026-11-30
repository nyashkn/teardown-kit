from teardown_kit.contracts import Assignment, Block
from teardown_kit.gates import against_artifact, mece


def mk(n_blocks=8, per=4):
    blocks = [
        Block(id=f"b{i}", name=f"block {i}", position=str(i)) for i in range(n_blocks)
    ]
    claims = [f"c{i}-{j}" for i in range(n_blocks) for j in range(per)]
    asg = [
        Assignment(claim_id=c, block_id=c.split("-")[0].replace("c", "b"))
        for c in claims
    ]
    return claims, blocks, asg


def test_good_set_passes():
    c, b, a = mk()
    assert mece(c, b, a).ok


def test_unmapped_and_double_assignment_fail():
    c, b, a = mk()
    r = mece(c + ["orphan"], b, a + [Assignment(claim_id="c0-0", block_id="b1")])
    assert (
        not r.ok
        and any("unmapped" in f for f in r.fails)
        and any("two blocks" in f for f in r.fails)
    )


def test_one_block_swallowing_everything_fails():
    c, b, a = mk()
    a = [Assignment(claim_id=x.claim_id, block_id="b0") for x in a]
    assert any("share" in f for f in mece(c, b, a).fails)


def test_catch_all_name_is_advisory_not_failure():
    c, b, a = mk()
    b[0].name = "Other things"
    r = mece(c, b, a)
    assert r.ok and r.advisory


def test_artifact_must_agree_with_mapping():
    _, b, a = mk(8, 4)
    page = "".join(
        f'<section data-block="b{i}" data-claim-count="4"></section>' for i in range(8)
    )
    assert against_artifact(page, b, a) == []
    assert against_artifact(
        page.replace('"b3" data-claim-count="4"', '"b3" data-claim-count="5"'), b, a
    )
