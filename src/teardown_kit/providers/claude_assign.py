"""Claude Code CLI classification: Claim -> Assignment, one chunk of claims per call (classify, then measure).

The model sees the axis, the block list (id, name, position, definition) and, per claim, open_code + quote.
Output is ids only. A claim the model leaves out, or maps to an unknown id, becomes block_id 'unmapped', which
the MECE gate then fails: that is the signal, never a silent fit.
Params: blocks (dir with Block jsonl + axis.json sidecar from derive), subject_file, subject, bin, model,
timeout, retries, chunk (default 80), chunk_workers, quote_chars.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from teardown_kit.contracts import Assignment, Block, Claim
from teardown_kit.providers import _claude_cli as cli
from teardown_kit.registry import register
from teardown_kit.runner import read_records

PROMPT = (Path(__file__).parent.parent / "prompts" / "assign.md").read_text()
UNMAPPED = "unmapped"


def _blocks(params: dict) -> tuple[list[Block], dict, str]:
    d = Path(params["blocks"])
    blocks = read_records(d, Block)
    meta = (
        json.loads((d / "axis.json").read_text()) if (d / "axis.json").exists() else {}
    )
    defs = {b["id"]: b["definition"] for b in meta.get("blocks", [])}
    text = "\n".join(
        f"- {b.id} | {b.name} | position {b.position}"
        + (f" | {defs[b.id]}" if b.id in defs else "")
        for b in blocks
    )
    return blocks, meta, text


def _parse(reply, n: int, ids: set[str]) -> dict[int, tuple[str, float]]:
    items = reply.get("assignments", []) if isinstance(reply, dict) else reply
    out: dict[int, tuple[str, float]] = {}
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        i, blk = it.get("n"), it.get("block")
        if isinstance(i, int) and 1 <= i <= n and blk in ids | {UNMAPPED}:
            conf = it.get("conf")
            out[i] = (
                blk,
                min(1.0, max(0.0, float(conf)))
                if isinstance(conf, (int, float))
                else 0.0,
            )
    return out


@register("assign", "claude_assign", inp=Claim, out=Assignment, version="1")
def claude_assign(recs: list[Claim], params: dict) -> list[Assignment]:
    blocks, meta, block_text = _blocks(params)
    subj = Path(params.get("subject_file", "subject.yml"))
    sy = yaml.safe_load(subj.read_text()) if subj.exists() else {}
    axis = meta.get("axis") or params.get("axis") or sy.get("axis") or ""
    subject = params.get("subject") or sy.get("subject") or "the subject"
    binary, model = params.get("bin", "claude"), params.get("model", "sonnet")
    timeout, retries = int(params.get("timeout", 600)), int(params.get("retries", 3))
    size, qc = int(params.get("chunk", 80)), int(params.get("quote_chars", 300))
    ids = {b.id for b in blocks}
    head = (
        PROMPT.replace("<<SUBJECT>>", subject)
        .replace("<<AXIS>>", axis)
        .replace("<<BLOCKS>>", block_text)
    )

    def run(chunk: list[Claim]) -> list[Assignment]:
        got: dict[int, tuple[str, float]] = {}
        for _ in range(2):  # second pass only for claims the model skipped
            todo = [i for i in range(1, len(chunk) + 1) if i not in got]
            if not todo:
                break
            lines = "\n".join(
                f'[{i}] {chunk[i - 1].open_code} | "{chunk[i - 1].quote[:qc]}"'
                for i in todo
            )
            reply = cli.call(
                binary,
                model,
                head.replace("<<CLAIMS>>", lines),
                timeout,
                retries,
                provider="claude_assign",
            )
            got |= {
                i: v for i, v in _parse(reply, len(chunk), ids).items() if i in todo
            }
        return [
            Assignment(
                claim_id=c.id,
                block_id=got.get(i, (UNMAPPED, 0.0))[0],
                confidence=got.get(i, (UNMAPPED, 0.0))[1],
                provider=f"claude_assign:{model}",
            )
            for i, c in enumerate(chunk, 1)
        ]

    chunks = [recs[i : i + size] for i in range(0, len(recs), size)]
    with ThreadPoolExecutor(
        max_workers=max(1, int(params.get("chunk_workers", 4)))
    ) as ex:
        return [a for part in ex.map(run, chunks) for a in part]
