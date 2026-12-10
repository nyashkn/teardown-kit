"""Gates on a derived block set (ported from an earlier teardown's gate). Pure functions, no I/O.

A block set is MECE over claims when every claim maps to exactly one known block, no block is stale or empty,
no block swallows most claims, and none is a catch-all. Limits are defaults, not laws: pass your own and
record what you learned in docs/friction-log.md (ADR 0006).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from teardown_kit.checks import ungrounded
from teardown_kit.contracts import Assignment, Block, DataSource, LineageEdge

SUSPICIOUS = re.compile(
    r"([_\- ]and[_\- ]|\bmisc\b|\bgeneral\b|\bvarious\b|\bother\b)", re.IGNORECASE
)


@dataclass
class MeceReport:
    ok: bool
    fails: list[str] = field(default_factory=list)
    advisory: list[str] = field(default_factory=list)
    per_block: dict[str, int] = field(default_factory=dict)


def mece(
    claim_ids: list[str],
    blocks: list[Block],
    assignments: list[Assignment],
    *,
    max_share: float = 0.40,
    min_count: int = 3,
    block_range: tuple[int, int] = (8, 12),
) -> MeceReport:
    names = {b.id for b in blocks}
    ids = set(claim_ids)
    mapping: dict[str, str] = {}
    fails: list[str] = []
    for a in assignments:
        if a.claim_id in mapping and mapping[a.claim_id] != a.block_id:
            fails.append(
                f"claim {a.claim_id} assigned to two blocks"
            )  # mutual exclusivity
        mapping[a.claim_id] = a.block_id
    unmapped = sorted(ids - set(mapping))
    stale = sorted(set(mapping) - ids)
    unknown = sorted({v for v in mapping.values() if v not in names})
    counts = Counter(v for k, v in mapping.items() if k in ids and v in names)
    per_block = {b: counts.get(b, 0) for b in sorted(names)}
    total = sum(per_block.values())
    share = max(per_block.values()) / total if total else 0.0
    lowest = min(per_block.values()) if per_block else 0
    if unmapped:
        fails.append(f"{len(unmapped)} unmapped claims, e.g. {unmapped[:3]}")
    if stale:
        fails.append(f"{len(stale)} assignments for unknown claims")
    if unknown:
        fails.append(f"assignments to unknown blocks {unknown}")
    if share > max_share:
        fails.append(f"max block share {share:.2f} > {max_share:.2f}")
    if lowest < min_count:
        fails.append(f"min block count {lowest} < {min_count}")
    if not block_range[0] <= len(names) <= block_range[1]:
        fails.append(f"block count {len(names)} outside {block_range}")
    advisory = [
        f"spot-check block {b.id} ({b.name}): name looks like a catch-all"
        for b in blocks
        if SUSPICIOUS.search(b.name)
    ]
    return MeceReport(not fails, fails, advisory, per_block)


def against_artifact(
    html: str, blocks: list[Block], assignments: list[Assignment]
) -> list[str]:
    """A correct mapping does not make a correct page: read data-block / data-claim-count back out of the HTML
    and return the disagreements (empty = the page matches the mapping)."""
    import html as htmllib

    counts = Counter(a.block_id for a in assignments)
    expected = {b.id: counts.get(b.id, 0) for b in blocks}
    found: dict[str, int] = {}
    for m in re.finditer(
        r'data-block=["\']([^"\']+)["\'][^>]*data-claim-count=["\'](\d+)["\']'
        r'|data-claim-count=["\'](\d+)["\'][^>]*data-block=["\']([^"\']+)["\']',
        html,
    ):
        found[htmllib.unescape(m.group(1) or m.group(4))] = int(
            m.group(2) or m.group(3)
        )
    out = [f"missing from artifact: {k}" for k in sorted(set(expected) - set(found))]
    out += [f"extra in artifact: {k}" for k in sorted(set(found) - set(expected))]
    out += [
        f"count mismatch {k}: mapping {expected[k]}, artifact {found[k]}"
        for k in expected
        if k in found and expected[k] != found[k]
    ]
    return out


def claim_dirs(root: Path | str) -> list[Path]:
    """Every claim set under an evidence root (`claims*`, excluding dropped and off-axis dirs), or the dir itself."""
    root = Path(root)
    if root.name.startswith("claims"):
        return [root] if root.is_dir() else []
    return sorted(
        d
        for d in root.glob("claims*")
        if d.is_dir() and "dropped" not in d.name and "offaxis" not in d.name
    )


def assign_dirs(root: Path | str) -> list[Path]:
    """Every assignment dir under an evidence root (`assign*`), or the dir itself."""
    root = Path(root)
    if root.name == "assign" or root.name.startswith("assign-"):
        return [root] if root.is_dir() else []
    return sorted(d for d in root.glob("assign*") if d.is_dir())


def evidence_report(root: Path | str) -> dict:
    """Every deterministic gate over an `evidence/` tree, as the JSON a site build cites.

    Web quotes, video quotes and third-party quotes are all checked against their own source file (SchoolAI's
    `gates.json` covered the web only and the check sat in the site build). Missing dirs are skipped, so the report is
    honest at every stage of a run.
    """
    from teardown_kit import runner
    from teardown_kit.contracts import Claim

    ev = Path(root)
    claims: dict[str, Claim] = {}
    per_dir: dict[str, int] = {}
    for d in claim_dirs(ev):
        got = runner.read_records(d, Claim)
        per_dir[d.name] = len(got)
        claims.update({c.id: c for c in got})
    asg: list[Assignment] = []
    for d in assign_dirs(ev):
        asg += runner.read_records(d, Assignment)
    blocks = (
        runner.read_records(ev / "blocks", Block) if (ev / "blocks").exists() else []
    )
    sources = (
        runner.read_records(ev / "data_sources", DataSource)
        if (ev / "data_sources").exists()
        else []
    )
    edges = (
        runner.read_records(ev / "lineage", LineageEdge)
        if (ev / "lineage").exists()
        else []
    )
    on = {a.claim_id for a in asg if a.block_id != "unmapped"}
    mapped = [a for a in asg if a.block_id != "unmapped"]
    rep = mece([c for c in claims if c in on], blocks, mapped) if blocks else None
    texts: dict[str, str] = {}
    for c in claims.values():
        f = Path(c.source_file)
        f = f if f.is_absolute() else ev.parent / f
        if f.is_file() and c.source_file not in texts:
            texts[c.source_file] = f.read_text(errors="replace")
    ungr = ungrounded(list(claims.values()), texts)
    lin = lineage_grounded(set(claims), sources, edges)
    return {
        "claims": per_dir,
        "mece": (
            {
                "ok": rep.ok,
                "fails": rep.fails,
                "blocks": len(blocks),
                "on_axis": len(on),
                "per_block": rep.per_block,
            }
            if rep
            else {"ok": False, "fails": ["no blocks or no assignments to gate"]}
        ),
        "grounded_quotes": {
            "checked": len(claims),
            "ungrounded": len(ungr),
            "ids": [c.id for c in ungr][:20],
            "source_files_read": len(texts),
            "claims_without_source_text": sum(
                1 for c in claims.values() if c.source_file not in texts
            ),
        },
        "lineage_grounded": {
            "sources": len(sources),
            "edges": len(edges),
            "failures": lin,
        },
    }


def lineage_grounded(
    claim_ids: set[str] | list[str],
    sources: list[DataSource],
    edges: list[LineageEdge],
) -> list[str]:
    """Data lineage must trace to evidence (ADR 0005, 0007): every source and edge cites >=1 claim, every cited
    claim exists, every edge points at a known source, and an edge is never graded above its source."""
    ids = set(claim_ids)
    known = {s.id for s in sources}
    rank = {"A": 0, "B": 1, "C": 2}
    src_grade = {s.id: s.grade for s in sources}
    out = [
        f"duplicate source id {i}"
        for i in sorted(known)
        if [s.id for s in sources].count(i) > 1
    ]
    for what, label, cited in (
        *((f"source {s.id}", s.name, s.evidence_claim_ids) for s in sources),
        *(
            (f"edge {e.source_id}/{e.feature}/{e.segment}", e.feature, e.claim_ids)
            for e in edges
        ),
    ):
        if not cited:
            out.append(f"{what} ({label}) cites no claim")
        out += [f"{what} cites unknown claim {c}" for c in cited if c not in ids]
    out += [
        f"edge to unknown source {e.source_id} ({e.feature})"
        for e in edges
        if e.source_id not in known
    ]
    out += [
        f"edge {e.source_id}/{e.feature} graded {e.grade} above its source ({src_grade[e.source_id]})"
        for e in edges
        if e.source_id in known and rank[e.grade] < rank[src_grade[e.source_id]]
    ]
    return out
