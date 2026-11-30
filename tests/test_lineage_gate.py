from teardown_kit.contracts import DataSource, LineageEdge
from teardown_kit.gates import lineage_grounded

IDS = {"c1", "c2"}


def src(i="s1", cites=("c1",), grade="B"):
    return DataSource(id=i, name="CoStar", evidence_claim_ids=list(cites), grade=grade)


def edge(cites=("c1",), source="s1", grade="B"):
    return LineageEdge(
        source_id=source, feature="valuation", claim_ids=list(cites), grade=grade
    )


def test_grounded_lineage_passes():
    assert lineage_grounded(IDS, [src()], [edge()]) == []


def test_source_without_claims_fires():  # live-fire: the gate must catch a bad case
    assert any(
        "cites no claim" in f for f in lineage_grounded(IDS, [src(cites=())], [])
    )


def test_edge_without_claims_fires():
    assert any(
        "cites no claim" in f for f in lineage_grounded(IDS, [src()], [edge(cites=())])
    )


def test_unknown_claim_id_fires_for_source_and_edge():
    fails = lineage_grounded(IDS, [src(cites=("zz",))], [edge(cites=("c1", "yy"))])
    assert sum("unknown claim" in f for f in fails) == 2


def test_edge_to_unknown_source_fires():
    assert any(
        "unknown source" in f
        for f in lineage_grounded(IDS, [src()], [edge(source="nope")])
    )


def test_edge_cannot_outrank_its_source():
    fails = lineage_grounded(IDS, [src(grade="C")], [edge(grade="B")])
    assert any("above its source" in f for f in fails)


def test_duplicate_source_ids_fire():
    assert any("duplicate" in f for f in lineage_grounded(IDS, [src(), src()], []))
