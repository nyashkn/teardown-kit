"""Decision proposer: a vision model proposes candidate rows for a human to verify by looking. Off by default.

A proposal is not evidence. It has no box, no claims and an `P01..` id, so `teardown-kit decisions validate` refuses it
until someone looks at the picture, draws the box, cites the claims and renumbers it. `send=false` prints the plan and
spends nothing. The prompt is `prompts/decisions.md` plus the subject's axis and lens vocabulary.

Params: subject_file (or subject/description/axis), blocks (Block jsonl + axis.json), lenses, root (default .), model
(google/gemini-2.5-flash), base_url (https://openrouter.ai/api/v1/chat/completions), api_key_env (OPENROUTER_API_KEY),
timeout (120), retries (3), max_images (20), send, transport (tests).
"""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

from teardown_kit import usage
from teardown_kit.contracts import Decision, LensTag, NewTerm, Screen
from teardown_kit.providers.decide_claims import lens_terms, load_blocks
from teardown_kit.providers.parallel_decisions import (
    HttpError,
    _post,
    _urllib_transport,
)
from teardown_kit.registry import DryRun, register
from teardown_kit.subject import context

PROMPT = Path(__file__).parent.parent / "prompts" / "decisions.md"
MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def _task(p: dict, blocks: list, lenses: dict[str, dict]) -> str:
    return (
        f"Subject: {p['subject']}. {p['description']}\nAxis: {p['axis']}\n"
        f"Axis blocks: {', '.join(b.id for b in blocks)}\n"
        f"Lenses: " + "; ".join(d["title"] for d in lenses.values()) + "\n\n"
        'Return JSON only: {"decisions": [ {...}, ... ]}, each object with title, element, what, communicates, why, '
        "actor, stage, lens (a list of {lens, term} for an existing term id, or {lens, new: {key, name, definition}}). "
        "Do not give a box, an id or a claim: a human adds those after looking. At most 5 rows; skip anything not "
        "clearly visible."
    )


@register("decisions", "gemini_propose", inp=Screen, out=Decision, version="1")
def gemini_propose(recs: list[Screen], params: dict) -> list[Decision]:
    p = dict(params)
    root = Path(p.get("root", "."))
    subj = Path(p.get("subject_file", "subject.yml"))
    ctx = context(subj.read_text()) if subj.exists() else {}
    p.update(
        subject=ctx.get("subject") or p.get("subject", "the subject"),
        description=ctx.get("description") or p.get("description", ""),
        axis=ctx.get("axis") or p.get("axis", ""),
    )
    blocks, _ = load_blocks(Path(p["blocks"]))
    lenses = lens_terms(Path(p["lenses"]))
    model = p.get("model", "google/gemini-2.5-flash")
    cap = int(p.get("max_images", 20))
    todo = [
        s
        for s in recs
        if not s.gap and s.file and Path(s.file).is_file() and s.kind == "web_page"
    ][:cap]
    send = str(p.get("send", "false")).lower() == "true"
    print(
        f"{len(todo)} images (cap {cap}), model {model}; proposals need a human",
        file=sys.stderr,
    )
    if not send:
        raise DryRun()
    key = os.environ.get(p.get("api_key_env", "OPENROUTER_API_KEY"), "")
    if not key and "transport" not in p:
        raise RuntimeError(
            "OPENROUTER_API_KEY not set (run under your secrets wrapper)"
        )
    transport = p.get("transport") or _urllib_transport
    hdr = {"Authorization": f"Bearer {key}"}
    task = _task(p, blocks, lenses)
    out: list[Decision] = []
    for n, s in enumerate(todo, 1):
        f = Path(s.file)
        img = base64.b64encode(f.read_bytes()).decode()
        body = {
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": PROMPT.read_text() + "\n\n" + task},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Propose the decisions on this screen.",
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{MIME.get(f.suffix.lower(), 'image/jpeg')};base64,{img}",
                                "detail": "high",
                            },
                        },
                    ],
                },
            ],
        }
        try:
            resp, secs = _post(
                transport,
                p.get("base_url", "https://openrouter.ai/api/v1/chat/completions"),
                hdr,
                body,
                float(p.get("timeout", 120)),
                int(p.get("retries", 3)),
            )
        except HttpError as e:
            if e.status in (401, 402, 403):
                raise
            continue
        usage.record(
            "gemini_propose",
            model,
            cost_usd=(resp.get("usage") or {}).get("cost"),
            input_tokens=(resp.get("usage") or {}).get("prompt_tokens") or 0,
            output_tokens=(resp.get("usage") or {}).get("completion_tokens") or 0,
            seconds=secs,
        )
        try:
            rows = json.loads(resp["choices"][0]["message"]["content"]).get(
                "decisions", []
            )
        except (KeyError, IndexError, ValueError, TypeError):
            continue
        rel = os.path.relpath(f, root) if str(f).startswith(str(root)) else s.file
        for i, r in enumerate(rows, 1):
            tags = []
            for t in r.get("lens") or []:
                if isinstance(t, dict) and t.get("new"):
                    tags.append(
                        LensTag(lens=t.get("lens", ""), new=NewTerm(**t["new"]))
                    )
                elif isinstance(t, dict) and t.get("term"):
                    tags.append(LensTag(lens=t.get("lens", ""), term=t["term"]))
            out.append(
                Decision(
                    id=f"P{n:02d}{i}",
                    title=str(r.get("title") or "")[:120],
                    screen=rel,
                    seen="screen",
                    element=str(r.get("element") or ""),
                    what=str(r.get("what") or ""),
                    communicates=r.get("communicates"),
                    why=str(r.get("why") or ""),
                    why_by="read",
                    claims=[],
                    lens=tags,
                    actor=r.get("actor"),
                    stage=r.get("stage"),
                )
            )
    return out
