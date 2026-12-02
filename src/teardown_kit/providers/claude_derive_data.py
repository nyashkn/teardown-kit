"""Claude Code CLI derivation of data lineage: Claim -> DataSource, then Claim + DataSource -> LineageEdge (ADR 0005, 0007).

Two providers in stage 'derive_data' (the runner takes one input and one output model per provider):
  claude_data_sources  Claim -> DataSource. Claims are deduped by normalised quote (llms-full.txt repeats site pages),
                       cut to the ones that mention data or client outputs, mapped in batches, then merged (entity names
                       normalised, origin = how ACQUIRED). Named by a document = grade B; inferred = grade C (hypothesis).
  claude_lineage       Claim -> LineageEdge, reading the DataSource files from params['data_sources'] (a directory).
                       Raw feature names are merged to canonical ones; edges cite claim ids.
Same headless pattern as claude_extract (signed-in subscription, no API key). Never invents: model output is filtered to
claim ids it was shown, and gates.lineage_grounded checks the files afterwards.
Params: bin, model, timeout, retries, batch, workers, subject, subject_file, segments, data_sources.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from teardown_kit import usage
from teardown_kit.contracts import Claim, DataSource, LineageEdge
from teardown_kit.registry import register
from teardown_kit.runner import read_records

PROMPTS = Path(__file__).parent.parent / "prompts"
SYSTEM = "You are a precise data-lineage analyst. Output JSON only."
TRANSIENT = re.compile(
    r"rate limit|overloaded|429|5\d\d|timeout|temporar|try again", re.IGNORECASE
)
ORIGINS = {
    "proprietary",
    "licensed",
    "public_record",
    "client_supplied",
    "derived",
    "unknown",
}
KINDS = [
    "transaction_registry",
    "listing_portal",
    "planning_register",
    "market_data_vendor",
    "client_documents",
    "client_model",
    "satellite_geo",
    "macro_stats",
    "legal_regulatory",
    "alt_data",
    "internal_model_output",
    "research_study",
    "site_telemetry",
    "aggregate_unspecified",
    "other",
]
DATA_HINT = re.compile(
    r"transaction|comparable|comps\b|registr|register|listing|satellite|imagery|market data|dataset|data feed|"
    r"planning|census|licen[cs]|public record|\bland\b|title|permit|macro|geospatial|data source|ingest|rent roll",
    re.IGNORECASE,
)

_sleep = time.sleep  # patched in tests


def _call(binary: str, model: str, prompt: str, timeout: int, retries: int) -> str:
    """One headless call; returns the model's text. Retries transient failures with backoff."""
    err = ""
    for attempt in range(retries + 1):
        if attempt:
            _sleep(5 * 2 ** (attempt - 1))
        try:
            with (
                tempfile.TemporaryDirectory() as td
            ):  # neutral cwd: no project CLAUDE.md or settings leak in
                r = subprocess.run(
                    [
                        binary,
                        "-p",
                        "--output-format",
                        "json",
                        "--model",
                        model,
                        "--tools",
                        "",
                        "--no-session-persistence",
                        "--setting-sources",
                        "",
                        "--strict-mcp-config",
                        "--disable-slash-commands",
                        "--system-prompt",
                        SYSTEM,
                    ],
                    input=prompt,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=td,
                )
        except subprocess.TimeoutExpired:
            err = f"timeout after {timeout}s"
            usage.record("claude_derive_data", model, failed=1, seconds=timeout)
            continue
        try:
            env = json.loads(r.stdout)
        except ValueError:
            err = f"exit {r.returncode}, not JSON: {(r.stderr or r.stdout)[:300]}"
            usage.record("claude_derive_data", model, failed=1)
            continue
        usage.record_claude("claude_derive_data", model, env, failed=bool(r.returncode))
        if (
            not r.returncode
            and not env.get("is_error")
            and isinstance(env.get("result"), str)
        ):
            if _find_json(env["result"]) is not None:
                return env["result"]
            err = f"no JSON in reply: {env['result'][:200]}"
            continue
        err = f"exit {r.returncode}: {str(env.get('result') or r.stderr)[:300]}"
        if not TRANSIENT.search(err) and r.returncode:
            break
    raise RuntimeError(f"claude failed after {retries + 1} attempts: {err}")


def _find_json(text: str):
    """First JSON array/object in text (fences or prose around it tolerated), else None."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"[\[{]", text):
        try:
            return dec.raw_decode(text[m.start() :])[0]
        except ValueError:
            continue
    return None


def _items(raw: str) -> list[dict]:
    data = _find_json(raw)
    if isinstance(data, dict):  # {"sources": [...]} and friends
        data = next((v for v in data.values() if isinstance(v, list)), [])
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _str(v) -> str | None:
    return v.strip() if isinstance(v, str) and v.strip() else None


def _strs(v) -> list[str]:
    return [s for x in (v if isinstance(v, list) else []) if (s := _str(x))]


def dedupe(claims: list[Claim]) -> list[Claim]:
    """One claim per normalised quote; llms-full.txt copies lose to the page they repeat."""
    seen: dict[str, Claim] = {}
    for c in sorted(claims, key=lambda c: "llms-full" in c.source_url):
        seen.setdefault(_norm(c.quote), c)
    return list(seen.values())


def candidates(claims: list[Claim]) -> list[Claim]:
    """Deduped claims that state data inputs or client outputs, or read like they imply data."""
    return [
        c
        for c in dedupe(claims)
        if c.data_inputs or c.client_outputs or DATA_HINT.search(c.quote + c.open_code)
    ]


def _line(c: Claim) -> str:
    d = {
        "id": c.id,
        "code": c.open_code,
        "quote": c.quote[:400],
        "segment": c.segment,
        "data_inputs": [d.model_dump(exclude_none=True) for d in c.data_inputs],
        "client_outputs": c.client_outputs,
    }
    return json.dumps({k: v for k, v in d.items() if v}, ensure_ascii=False)


def _ctx(params: dict) -> tuple[str, list[str]]:
    f = Path(params.get("subject_file", "subject.yml"))
    meta = yaml.safe_load(f.read_text()) if f.exists() else {}
    segs = params.get("segments")
    segs = segs.split(",") if isinstance(segs, str) else (meta.get("segments") or [])
    return params.get("subject") or meta.get("subject") or "the subject", segs


def _fill(name: str, subject: str, segs: list[str] | None = None) -> str:
    return (
        (PROMPTS / name)
        .read_text()
        .replace("<<SUBJECT>>", subject)
        .replace("<<KINDS>>", ", ".join(KINDS))
        .replace("<<SEGMENTS>>", ", ".join(segs or []) or "unspecified")
    )


class _Llm:
    def __init__(self, params: dict):
        self.bin, self.model = (
            params.get("bin", "claude"),
            params.get("model", "sonnet"),
        )
        self.timeout, self.retries = (
            int(params.get("timeout", 900)),
            int(params.get("retries", 3)),
        )
        self.batch, self.workers = (
            int(params.get("batch", 50)),
            int(params.get("workers", 4)),
        )

    def __call__(self, prompt: str) -> list[dict]:
        return _items(_call(self.bin, self.model, prompt, self.timeout, self.retries))

    def map(
        self, head: str, claims: list[Claim], preamble: str = ""
    ) -> list[list[dict]]:
        parts = [claims[i : i + self.batch] for i in range(0, len(claims), self.batch)]
        with ThreadPoolExecutor(max_workers=max(1, self.workers)) as ex:
            return list(
                ex.map(
                    lambda b: self(
                        f"{head}\n\n{preamble}<claims>\n"
                        + "\n".join(_line(c) for c in b)
                        + "\n</claims>"
                    ),
                    parts,
                )
            )


def _groups(
    reply: list[dict], n: int, key: str = "members"
) -> list[tuple[dict, list[int]]]:
    """Merge groups from the model; indices it dropped or repeated become singletons / are ignored (nothing lost)."""
    used: set[int] = set()
    out: list[tuple[dict, list[int]]] = []
    for g in reply:
        idx = [
            i
            for i in g.get(key) or []
            if isinstance(i, int) and 0 <= i < n and i not in used
        ]
        used.update(idx)
        if idx:
            out.append((g, idx))
    return out + [({}, [i]) for i in range(n) if i not in used]


def _origin(v) -> str:
    return v if v in ORIGINS else "unknown"


def _slug(name: str) -> str:
    return re.sub(r"\s+", "-", _norm(name))[:40] or "source"


@register("derive_data", "claude_data_sources", inp=Claim, out=DataSource, version="1")
def claude_data_sources(recs: list[Claim], params: dict) -> list[DataSource]:
    """Claim -> DataSource (one shard: names must be merged across every claim)."""
    subject, _ = _ctx(params)
    llm = _Llm(params)
    claims = candidates(recs)
    by_id = {c.id: c for c in claims}
    cands: list[dict] = []
    for reply in llm.map(_fill("data_sources_map.md", subject), claims):
        for it in reply:
            name = _str(it.get("name"))
            ids = [i for i in _strs(it.get("claim_ids")) if i in by_id]
            if name and ids:  # no claim behind it = not a source
                cands.append(
                    {
                        "name": name,
                        "vendor_tag": _str(it.get("vendor_tag")),
                        "origin": _origin(it.get("origin")),
                        "kind": it.get("kind") if it.get("kind") in KINDS else "other",
                        "geography": _strs(it.get("geography")),
                        "grain": _str(it.get("grain")),
                        "freshness": _str(it.get("freshness")),
                        "named": it.get("named") is True,
                        "claim_ids": ids,
                    }
                )
    if not cands:
        return []
    listing = "\n".join(
        f"{i} | {c['name']} | {c['origin']} | {c['kind']} | {','.join(c['geography'])} | {len(c['claim_ids'])}"
        for i, c in enumerate(cands)
    )
    merged = _groups(
        llm(
            f"{_fill('data_sources_merge.md', subject)}\n\n<candidates>\n{listing}\n</candidates>"
        ),
        len(cands),
    )
    out: list[DataSource] = []
    taken: Counter = Counter()
    for g, idx in merged:
        mem = [cands[i] for i in idx]
        name = _str(g.get("name")) or mem[0]["name"]
        ids = list(dict.fromkeys(i for m in mem for i in m["claim_ids"]))
        named = [m for m in mem if m["named"]]
        named_names = {_norm(m["name"]) for m in named}
        if named:
            named_names |= {_norm(a) for a in _strs(g.get("aliases"))}
        named_names.discard("")
        # grade B only if the vendor's own words (quote or data_inputs) carry one of the names
        hay = [
            _norm(c.quote) + " " + " ".join(_norm(d.name) for d in c.data_inputs)
            for c in (by_id[i] for i in ids)
        ]
        origin = g.get("origin") if g.get("origin") in ORIGINS else None
        origin = origin or Counter(m["origin"] for m in mem).most_common(1)[0][0]
        # or a cited claim records a data input of the same acquisition class (client-side classes have no proper name)
        grounded = bool(named) and (
            any(k in h for k in named_names for h in hay)
            or any(
                d.origin == origin != "unknown"
                for i in ids
                for d in by_id[i].data_inputs
            )
        )
        slug = _slug(name)
        taken[slug] += 1
        out.append(
            DataSource(
                id=f"ds-{slug}" + (f"-{taken[slug]}" if taken[slug] > 1 else ""),
                name=name,
                origin=origin,
                vendor_tag=_str(g.get("vendor_tag"))
                or next((m["vendor_tag"] for m in mem if m["vendor_tag"]), None),
                kind=g.get("kind") if g.get("kind") in KINDS else mem[0]["kind"],
                aliases=sorted(
                    ({m["name"] for m in mem} | set(_strs(g.get("aliases")))) - {name}
                ),
                geography=list(dict.fromkeys(x for m in mem for x in m["geography"])),
                grain=next((m["grain"] for m in mem if m["grain"]), None),
                freshness=next((m["freshness"] for m in mem if m["freshness"]), None),
                grade="B" if grounded else "C",
                evidence_claim_ids=ids,
            )
        )
    return sorted(out, key=lambda s: s.id)


@register("derive_data", "claude_lineage", inp=Claim, out=LineageEdge, version="1")
def claude_lineage(recs: list[Claim], params: dict) -> list[LineageEdge]:
    """Claim -> LineageEdge (one shard). Needs params['data_sources'] = directory of DataSource jsonl."""
    if "data_sources" not in params:
        raise ValueError(
            "claude_lineage needs --param data_sources=<dir of DataSource files>"
        )
    subject, segs = _ctx(params)
    sources = {s.id: s for s in read_records(Path(params["data_sources"]), DataSource)}
    llm = _Llm(params)
    claims = candidates(recs)
    by_id = {c.id: c for c in claims}
    registry = (
        "<sources>\n"
        + "\n".join(
            f"{s.id} | {s.name} | {s.kind} | {s.origin} | grade {s.grade}"
            for s in sources.values()
        )
        + "\n</sources>\n\n"
    )
    raw: list[dict] = []
    for reply in llm.map(_fill("lineage_map.md", subject, segs), claims, registry):
        for it in reply:
            feature, ids = (
                _str(it.get("feature")),
                [i for i in _strs(it.get("claim_ids")) if i in by_id],
            )
            if it.get("source_id") in sources and feature and ids:
                seg = it.get("segment")
                raw.append(
                    {
                        "source_id": it["source_id"],
                        "feature": feature,
                        "segment": seg if seg in segs else by_id[ids[0]].segment,
                        "client_output": _str(it.get("client_output")),
                        "claim_ids": ids,
                        "grade": it.get("grade"),
                    }
                )
    if not raw:
        return []
    names = Counter(r["feature"] for r in raw)
    order = sorted(names)
    listing = "\n".join(f"{i} | {n} | {names[n]}" for i, n in enumerate(order))
    canon = {
        order[i]: _str(g.get("feature")) or order[idx[0]]
        for g, idx in _groups(
            llm(
                f"{_fill('lineage_features.md', subject)}\n\n<features>\n{listing}\n</features>"
            ),
            len(order),
        )
        for i in idx
    }
    edges: dict[tuple, LineageEdge] = {}
    for r in raw:
        src = sources[r["source_id"]]
        # B needs the model's say-so, a B source, and a cited claim that is also evidence for the source
        b = (
            r["grade"] == "B"
            and src.grade == "B"
            and set(r["claim_ids"]) & set(src.evidence_claim_ids)
        )
        k = (r["source_id"], canon[r["feature"]], r["segment"], r["client_output"])
        e = edges.setdefault(
            k,
            LineageEdge(
                source_id=k[0],
                feature=k[1],
                segment=k[2],
                client_output=k[3],
                grade="C",
            ),
        )
        e.claim_ids = list(dict.fromkeys([*e.claim_ids, *r["claim_ids"]]))
        e.grade = "B" if b or e.grade == "B" else "C"
    return sorted(
        edges.values(), key=lambda e: (e.feature, e.source_id, str(e.segment))
    )


# ---- render: data_sources.yml + docs/data-findings.md from the derived files (no model calls) ----
IMPLIED = {
    "proprietary": "proprietary",
    "licensed": "licensed",
    "partner-supplied": "licensed",
    "public": "public_record",
}
HAND = "<!-- hand-written below: kept on re-render -->"


def _table(head: list[str], rows: list[list]) -> str:
    esc = lambda v: str(v).replace("|", "/").replace("\n", " ")
    return "\n".join(
        [
            "| " + " | ".join(head) + " |",
            "|" + "---|" * len(head),
            *("| " + " | ".join(esc(c) for c in r) + " |" for r in rows),
        ]
    )


def render(subject_dir: Path) -> tuple[Path, Path]:
    d = Path(subject_dir)
    claims = read_records(d / "evidence" / "claims", Claim)
    sources = read_records(d / "evidence" / "data_sources", DataSource)
    edges = read_records(d / "evidence" / "lineage", LineageEdge)
    by_src: dict[str, list[LineageEdge]] = {s.id: [] for s in sources}
    for e in edges:
        by_src[e.source_id].append(e)
    feats = lambda s: sorted({e.feature for e in by_src[s.id]})
    outs = lambda s: sorted({e.client_output for e in by_src[s.id] if e.client_output})
    ordered = sorted(
        sources, key=lambda s: (s.kind, -len(s.evidence_claim_ids), s.name)
    )

    reg: dict[str, list[dict]] = {}
    for s in ordered:
        reg.setdefault(s.kind, []).append(
            {
                "name": s.name,
                "id": s.id,
                "origin": s.origin,
                "vendor_tag": s.vendor_tag,
                "geographies": s.geography,
                "grain": s.grain,
                "freshness": s.freshness,
                "features": feats(s),
                "client_outputs": outs(s),
                "grade": s.grade,
                "supporting_claims": len(s.evidence_claim_ids),
            }
        )
    yml = d / "data_sources.yml"
    yml.write_text(yaml.safe_dump(reg, sort_keys=False, allow_unicode=True, width=120))

    kinds = sorted(reg)
    feature_names = sorted({e.feature for e in edges})
    kind_of = {s.id: s.kind for s in sources}
    cell: dict[tuple[str, str], set[str]] = {}
    for e in edges:
        cell.setdefault((e.feature, kind_of[e.source_id]), set()).add(e.source_id)
    matrix = _table(
        ["feature", *kinds],
        [[f, *[len(cell.get((f, k), ())) or "" for k in kinds]] for f in feature_names],
    )

    uniq = dedupe(claims)
    seg_out: dict[str, Counter] = {}
    for c in uniq:
        for o in c.client_outputs:
            seg_out.setdefault(c.segment or "(unspecified)", Counter())[
                o.strip().lower()
            ] += 1
    out_sec = "\n\n".join(
        f"**{seg}** ({sum(cn.values())} mentions, {len(cn)} distinct)\n\n"
        + "; ".join(f"{o} ({n})" if n > 1 else o for o, n in cn.most_common(25))
        for seg, cn in sorted(seg_out.items(), key=lambda kv: -sum(kv[1].values()))
    )

    def implied(s: DataSource) -> str | None:
        return IMPLIED.get((s.vendor_tag or "").strip().lower())

    wrong = [
        s
        for s in ordered
        if implied(s) and implied(s) != s.origin and s.origin != "unknown"
    ]
    unverif = [s for s in ordered if implied(s) and s.origin == "unknown"]
    row = lambda s: [
        s.name,
        s.vendor_tag,
        s.origin,
        s.kind,
        ", ".join(s.evidence_claim_ids[:4]),
    ]
    hyp = [s for s in ordered if s.grade == "C"]
    unknown = [s for s in ordered if s.origin == "unknown" and s.grade == "B"]
    kinds_c = Counter(s.kind for s in hyp)
    cnt = lambda xs, k: Counter(getattr(s, k) for s in xs)
    prev = d / "docs" / "data-findings.md"
    keep = prev.read_text().partition(HAND)[2] if prev.exists() else "\n"
    md = f"""# Data findings

Generated by {"python -m teardown_kit.providers.claude_derive_data render"} from evidence/data_sources, evidence/lineage and
evidence/claims ({len(claims)} claims, {len(uniq)} after dedupe by normalised quote). Grade B = a document names or describes the
source; grade C = inferred from a feature (hypothesis). Origin is how the data is ACQUIRED, not what the vendor calls it.

**{len(sources)} sources** ({cnt(sources, "grade")["B"]} B, {cnt(sources, "grade")["C"]} C) | origin {dict(cnt(sources, "origin"))} |
**{len(edges)} lineage edges** over {len(feature_names)} features ({sum(e.grade == "B" for e in edges)} B, {sum(e.grade == "C" for e in edges)} C).

## (a) Sources

{_table(["name", "origin", "vendor tag", "kind", "geography", "grade", "claims", "features"], [[s.name, s.origin, s.vendor_tag or "", s.kind, ", ".join(s.geography), s.grade, len(s.evidence_claim_ids), len(feats(s))] for s in ordered])}

## (b) Feature x data kind (number of distinct sources feeding the feature)

{matrix}

## (c) What the client gets back (client_outputs, by segment)

Most claims do not say which segment a statement addresses, so most outputs sit under (unspecified).

{out_sec}

## (d) Where the vendor's own tag disagrees with acquisition

Vendor tag contradicts how the cited text says the data is acquired ({len(wrong)}):

{_table(["source", "vendor tag", "acquired", "kind", "claims"], [row(s) for s in wrong]) if wrong else "none"}

Vendor tag cannot be checked because the text never says how the data is acquired ({len(unverif)}):

{_table(["source", "vendor tag", "acquired", "kind", "claims"], [row(s) for s in unverif]) if unverif else "none"}

## (e) Gaps and hypotheses

Inferred sources (grade C, {len(hyp)}): a feature implies this data and no document names it. By kind: {dict(kinds_c)}.

{_table(["hypothesis", "origin", "kind", "claims"], [[s.name, s.origin, s.kind, ", ".join(s.evidence_claim_ids[:4])] for s in hyp])}

Named by the vendor but acquisition unstated (origin unknown, grade B: {len(unknown)}):
{", ".join(s.name for s in unknown) or "none"}

{HAND}{keep}"""
    prev.parent.mkdir(parents=True, exist_ok=True)
    prev.write_text(md)
    return yml, prev


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="claude_derive_data")
    ap.add_argument("cmd", choices=["render"])
    ap.add_argument("--subject", required=True, type=Path, help="subject directory")
    a = ap.parse_args(argv)
    print(*render(a.subject), sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
