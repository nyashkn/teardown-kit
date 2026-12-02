"""Gemini Decisions image classifier: classify_image (Screen -> Screen). Leaf: registers on import.

One request per image (OpenRouter POST /api/alpha/decisions, model google/gemini-decision-1, image as a data URL at
detail=high) with three questions: image kind (choice), decision-stage block (choice + 'none'), has readable text (noul).
Sets image_kind, block_id, confidence (the kind answer's), has_text. A refusal, a missing answer or a rejected image is
kept and flagged, never guessed; confidence < flag_below (0.6) is kept and flagged. Gap records pass through untouched.
The key (OPENROUTER_API_KEY, run under infisical-kn-personal-dev) goes in a header and is never logged.
"""

from __future__ import annotations

import base64
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from teardown_kit import usage
from teardown_kit.contracts import Screen
from teardown_kit.providers.parallel_decisions import (
    HttpError,
    _post,
    _urllib_transport,
)
from teardown_kit.registry import register

KINDS = {
    "product_ui": "a screen of the software product itself: app or web UI, workflow, table, map, chat or agent panel",
    "dashboard_or_chart": "a standalone chart, graph, KPI tile or analytics dashboard",
    "document_or_report_mockup": "a mock-up of a generated document: IC memo, valuation report, PDF, spreadsheet",
    "presenter_talking_head": "a person speaking to camera or posing, including founders or team members",
    "slide_or_title_card": "a slide, text-only title card, caption screen or end card",
    "logo_or_brand": "a logo, wordmark, brand graphic or partner logo strip",
    "stock_photo_or_decor": "photography (buildings, skyline, interiors), illustration or decorative art with no product screen",
    "other": "anything else, or unreadable",
}
MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def load_blocks(path: str | Path) -> list[dict]:
    p = Path(path)
    files = sorted(p.glob("*.jsonl")) if p.is_dir() else [p]
    return [
        json.loads(ln) for f in files for ln in f.read_text().splitlines() if ln.strip()
    ]


def _answer(ans: dict | None, key: str):
    """(value, confidence) or None for a refusal / missing / malformed answer."""
    if not ans or ans.get("type") == "refusal" or key not in ans:
        return None
    return ans[key], ans.get("confidence")


def _flag(s: Screen, **kw) -> Screen:
    return s.model_copy(update={"flagged": True, **kw})


def classify_one(s: Screen, blocks: list[dict], p: dict) -> Screen:
    if s.gap or not s.file:
        return s
    f = Path(s.file)
    if not f.exists() or f.suffix.lower() not in MIME:
        return _flag(s)
    blocks_txt = "\n".join(
        f"- {b['id']}: {b['name']} ({b.get('position', '')})" for b in blocks
    )
    text = (
        "A screenshot, page image or video frame from the website or demo videos of a real-estate investment software "
        f"vendor ({p.get('subject', 'the subject')}).\nIMAGE KINDS:\n"
        + "\n".join(f"- {k}: {v}" for k, v in KINDS.items())
        + "\nDECISION-STAGE BLOCKS (the stage of a real-estate decision a product screen serves):\n"
        + blocks_txt
        + "\n- none: not a product screen, or no stage is identifiable\nIMAGE:"
    )
    img = base64.b64encode(f.read_bytes()).decode()
    body = {
        "model": p["model"],
        "state": [
            {"type": "text", "text": text},
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:{MIME[f.suffix.lower()]};base64,{img}",
                    "detail": "high",
                },
            },
        ],
        "questions": {
            "kind": {
                "type": "choice",
                "instructions": "What does this image mainly show?",
                "criteria": {k: k for k in KINDS},
            },
            "block": {
                "type": "choice",
                "instructions": "Which decision-stage block does the product screen shown serve? 'none' if it is not a product screen.",
                "criteria": {k: k for k in [*(b["id"] for b in blocks), "none"]},
            },
            "text": {
                "type": "noul",
                "instructions": "Does the image contain readable text or numbers?",
            },
        },
    }
    try:
        resp, secs = _post(
            p["transport"],
            p["url"],
            {"Authorization": f"Bearer {p['key']}"},
            body,
            p["timeout"],
            p["retries"],
        )
    except HttpError as e:
        if e.status in (401, 402, 403):
            raise  # auth/credit problems must stop the run, not flag every image
        return _flag(s)
    usage.record(
        "gemini_decisions", p["model"], seconds=secs
    )  # price unpublished: cost stays unknown
    ans = resp.get("answers", {})
    kind, block, txt = (
        _answer(ans.get("kind"), "choice"),
        _answer(ans.get("block"), "choice"),
        _answer(ans.get("text"), "noul"),
    )
    if kind is None:
        return _flag(s, has_text=txt[0] if txt else None)
    conf = (
        kind[1]
        if kind[1] is not None
        else ans["kind"].get("probabilities", {}).get(kind[0])
    )
    return s.model_copy(
        update={
            "image_kind": kind[0],
            "confidence": conf,
            "block_id": block[0] if block and block[0] != "none" else None,
            "has_text": txt[0] if txt else None,
            "flagged": conf is None or conf < p["flag_below"],
        }
    )


@register("classify_image", "gemini_decisions", inp=Screen, out=Screen, version="1")
def gemini_decisions(recs: list[Screen], params: dict) -> list[Screen]:
    """Params: blocks_file (Block JSONL file or dir; required), model (google/gemini-decision-1), base_url
    (https://openrouter.ai/api/alpha/decisions), api_key_env (OPENROUTER_API_KEY), timeout (120), retries (4),
    concurrency (4), flag_below (0.6), transport (callable(url, headers, body, timeout) -> dict; tests stub it)."""
    transport = params.get("transport") or _urllib_transport
    key = os.environ.get(params.get("api_key_env", "OPENROUTER_API_KEY"), "")
    if not key and "transport" not in params:
        raise RuntimeError(
            "OPENROUTER_API_KEY not set (run under infisical-kn-personal-dev)"
        )
    p = {
        "transport": transport,
        "key": key,
        "model": params.get("model", "google/gemini-decision-1"),
        "url": params.get("base_url", "https://openrouter.ai/api/alpha/decisions"),
        "timeout": float(params.get("timeout", 120)),
        "retries": int(params.get("retries", 4)),
        "flag_below": float(params.get("flag_below", 0.6)),
        "subject": params.get("subject", "the subject"),
    }
    blocks = load_blocks(params["blocks_file"])
    with ThreadPoolExecutor(
        max_workers=max(1, int(params.get("concurrency", 4)))
    ) as ex:
        return list(ex.map(lambda s: classify_one(s, blocks, p), recs))
