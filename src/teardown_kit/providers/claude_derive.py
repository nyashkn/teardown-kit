"""Claude Code CLI derivation: ALL Claims -> Blocks on one axis (ADR 0005).

The model sees only the unique open_code strings plus the provisional axis sentence: no quotes, no categories,
no vendor names. It reports whether the axis holds against the codes and, if not, the better axis (never
force-fits). Too many codes for one prompt: each stratified batch derives candidates, a merge call reconciles.
Block has no definition field, so definitions and the axis verdict go to the sidecar JSON at params['meta'].
Params: axis (default subject.yml axis), subject_file, subject, bin, model, timeout, retries, attempts,
min_blocks, max_blocks, max_chars, meta.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from teardown_kit.contracts import Block, Claim
from teardown_kit.gates import SUSPICIOUS
from teardown_kit.providers import _claude_cli as cli
from teardown_kit.registry import register

PROMPTS = Path(__file__).parent.parent / "prompts"


def _fill(tpl: str, **kv: str) -> str:
    for k, v in kv.items():
        tpl = tpl.replace(f"<<{k}>>", v)
    return tpl


def problems(res, lo: int, hi: int) -> list[str]:
    """Why a model reply is not a usable block set (empty = fine)."""
    bs = res.get("blocks") if isinstance(res, dict) else None
    if not isinstance(bs, list) or not bs:
        return ["no 'blocks' list"]
    out = []
    if not lo <= len(bs) <= hi:
        out.append(f"{len(bs)} blocks, need {lo}-{hi}")
    ids = [str(b.get("id", "")) for b in bs if isinstance(b, dict)]
    if len(ids) != len(bs) or len(set(ids)) != len(ids) or not all(ids):
        out.append("every block needs a distinct non-empty id")
    for b in bs:
        if isinstance(b, dict) and not all(
            b.get(k) for k in ("name", "position", "definition")
        ):
            out.append(f"block {b.get('id')} lacks name/position/definition")
        elif isinstance(b, dict) and SUSPICIOUS.search(str(b["name"])):
            out.append(f"block name {b['name']!r} looks like a catch-all or compound")
    if not isinstance(res.get("axis"), str) or not isinstance(
        res.get("axis_holds"), bool
    ):
        out.append("need 'axis' (string) and 'axis_holds' (boolean)")
    return out


def _ask(prompt: str, p: dict, lo: int, hi: int) -> dict:
    """Call, validate, and on a bad block set tell the model what was wrong (up to attempts times)."""
    ask, bad = prompt, []
    for _ in range(p["attempts"]):
        res = cli.call(
            p["bin"],
            p["model"],
            ask,
            p["timeout"],
            p["retries"],
            provider="claude_derive",
        )
        bad = problems(res, lo, hi)
        if not bad:
            return res
        ask = (
            prompt
            + "\n\nYour previous answer was rejected: "
            + "; ".join(bad)
            + ". Fix it."
        )
    raise RuntimeError(f"no valid block set after {p['attempts']} attempts: {bad}")


def _settings(params: dict) -> dict:
    subj = Path(params.get("subject_file", "subject.yml"))
    meta = yaml.safe_load(subj.read_text()) if subj.exists() else {}
    axis = params.get("axis") or meta.get("axis")
    if not axis:
        raise ValueError(
            "derive needs an axis: pass axis=... or subject_file with an axis"
        )
    return {
        "axis": str(axis),
        "subject": params.get("subject") or meta.get("subject") or "the subject",
        "bin": params.get("bin", "claude"),
        "model": params.get("model", "opus"),
        "timeout": int(params.get("timeout", 900)),
        "retries": int(params.get("retries", 3)),
        "attempts": int(params.get("attempts", 3)),
        "lo": int(params.get("min_blocks", 8)),
        "hi": int(params.get("max_blocks", 12)),
        "max_chars": int(params.get("max_chars", 250000)),
        "meta": params.get("meta"),
    }


def _batches(codes: list[str], max_chars: int) -> list[list[str]]:
    k = 1
    while sum(map(len, codes)) / k > max_chars:
        k += 1
    return [
        codes[i::k] for i in range(k)
    ]  # round-robin: every batch samples the whole corpus


@register("derive", "claude_derive", inp=Claim, out=Block, version="1")
def claude_derive(recs: list[Claim], params: dict) -> list[Block]:
    s = _settings(params)
    codes = list(
        dict.fromkeys(c.open_code.strip() for c in recs if c.open_code.strip())
    )
    if not codes:
        return []
    head = {
        "SUBJECT": s["subject"],
        "AXIS": s["axis"],
        "MIN": str(s["lo"]),
        "MAX": str(s["hi"]),
    }
    tpl = (PROMPTS / "derive.md").read_text()
    batches = _batches(codes, s["max_chars"])
    sets = [
        _ask(_fill(tpl, **head, N=str(len(b)), CODES="\n".join(b)), s, s["lo"], s["hi"])
        for b in batches
    ]
    res = sets[0]
    if len(sets) > 1:
        cand = "\n\n".join(
            f"Pass {i}: axis_holds={r['axis_holds']}, axis={r['axis']!r}\n"
            + json.dumps(r["blocks"], indent=1)
            for i, r in enumerate(sets, 1)
        )
        res = _ask(
            _fill((PROMPTS / "derive_merge.md").read_text(), **head, CANDIDATES=cand),
            s,
            s["lo"],
            s["hi"],
        )
    blocks = [
        Block(
            id=re.sub(r"[^a-z0-9]+", "-", str(b["id"]).lower()).strip("-"),
            name=str(b["name"]),
            position=f"{n:02d} {b['position']}",
        )
        for n, b in enumerate(res["blocks"], 1)
    ]
    if s["meta"]:
        Path(s["meta"]).parent.mkdir(parents=True, exist_ok=True)
        Path(s["meta"]).write_text(
            json.dumps(
                {
                    "axis_provisional": s["axis"],
                    "axis": res["axis"],
                    "axis_holds": res["axis_holds"],
                    "evidence": res.get("evidence"),
                    "off_axis_share": res.get("off_axis_share"),
                    "model": s["model"],
                    "n_codes": len(codes),
                    "n_batches": len(batches),
                    "blocks": [
                        {
                            "id": blk.id,
                            "name": blk.name,
                            "position": blk.position,
                            "definition": str(b["definition"]),
                        }
                        for blk, b in zip(blocks, res["blocks"], strict=True)
                    ],
                },
                indent=1,
            )
        )
    return blocks
