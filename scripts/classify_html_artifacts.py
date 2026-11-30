#!/usr/bin/env python3
"""Classify past HTML artifacts for reuse with Gemini Decisions (OpenRouter). Run under infisical-kn-personal-dev:
  infisical-kn-personal-dev uv run python scripts/classify_html_artifacts.py [--limit N]
Reads docs/html-artifact-inventory.jsonl, skips content duplicates and _daemon/staging copies, writes
docs/html-artifact-classified.jsonl and docs/html-artifact-reuse.md. Input to the model is the visible text only
(first 2,500 chars); no key is logged.
"""

import argparse
import collections
import html
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from teardown_kit.providers.parallel_decisions import (
    HttpError,
    _post,
    _urllib_transport,
)

DOCS = Path(__file__).resolve().parent.parent / "docs"
KINDS = {
    "explainer_report": "explains a concept, system or findings in prose with some visuals",
    "plan_or_roadmap": "an implementation plan, roadmap, milestones or rollout",
    "flow_or_architecture_diagram": "a flowchart, architecture, data-flow or module map",
    "comparison_or_decision": "options compared for a decision",
    "dashboard_or_data_view": "metrics, tables, charts or a dashboard",
    "message_or_email_draft": "a draft email, message or comment for a person",
    "prototype_or_mock": "a UI prototype, mock-up or clickable flow",
    "review_or_audit": "a code review, PR write-up, audit or checklist",
    "status_or_timeline": "a status report, incident or event timeline",
    "other": "anything else",
}
QUESTIONS = {
    "kind": {
        "type": "choice",
        "instructions": "What kind of artifact is this?",
        "criteria": dict(zip(KINDS, KINDS)),
    },
    "teardown_template": {
        "type": "noul",
        "instructions": "Would this page's layout or visual pattern be a good reusable template for a product-teardown report (segments, data flows, evidence, verdicts)?",
    },
    "diagram": {
        "type": "noul",
        "instructions": "Does the page contain a diagram, chart or other visual explanation (not just text and tables)?",
    },
    "polished": {
        "type": "noul",
        "instructions": "Is this a finished, polished, shareable artifact (not a throwaway draft or fragment)?",
    },
}


def visible(path: str) -> str:
    try:
        t = Path(path).read_text(errors="replace")
    except OSError:
        return ""
    t = re.sub(r"(?is)<(script|style|svg).*?</\1>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()[:2500]


def classify(rec, key):
    body = {
        "model": "google/gemini-decision-1",
        "state": [
            {
                "type": "text",
                "text": f"HTML ARTIFACT\nTitle: {rec.get('title')}\nFile: {rec['path'].rsplit('/', 1)[-1]}\nVISIBLE TEXT:\n{visible(rec['path'])}",
            }
        ],
        "questions": QUESTIONS,
    }
    try:
        resp, _ = _post(
            _urllib_transport,
            "https://openrouter.ai/api/alpha/decisions",
            {"Authorization": f"Bearer {key}"},
            body,
            120.0,
            4,
        )
    except HttpError as e:
        if e.status in (401, 402, 403):
            raise
        return {**rec, "error": str(e.status)}
    a = resp.get("answers", {})
    g = lambda q, k: (a.get(q) or {}).get(k)
    return {
        **{
            k: rec[k]
            for k in (
                "path",
                "size_bytes",
                "mtime",
                "source_tool",
                "archetype",
                "title",
            )
        },
        "kind": g("kind", "choice"),
        "kind_conf": g("kind", "confidence"),
        "teardown_template": g("teardown_template", "noul"),
        "diagram": g("diagram", "noul"),
        "polished": g("polished", "noul"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    n = ap.parse_args()
    key = os.environ["OPENROUTER_API_KEY"]
    recs = [
        json.loads(l)
        for l in (DOCS / "html-artifact-inventory.jsonl").read_text().splitlines()
    ]
    recs = [
        r
        for r in recs
        if not r.get("dup_of")
        and "/_daemon/staging/" not in r["path"]
        and r["size_bytes"] > 3000
    ]
    if n.limit:
        recs = recs[: n.limit]
    with ThreadPoolExecutor(8) as ex:
        out = list(ex.map(lambda r: classify(r, key), recs))
    (DOCS / "html-artifact-classified.jsonl").write_text(
        "".join(json.dumps(o) + "\n" for o in out)
    )
    ok = [o for o in out if "error" not in o]
    kinds = collections.Counter(o["kind"] for o in ok)
    top = sorted(
        (o for o in ok if o["diagram"] is not None),
        key=lambda o: -((o["teardown_template"] or 0) * (o["polished"] or 0)),
    )[:40]
    md = [
        f"# HTML artifacts: reuse classification (Gemini Decisions)\n\n{len(ok)} classified of {len(recs)} candidates (content duplicates, staging copies and files under 3 KB skipped; {len(out) - len(ok)} errors).\n",
        "Kind counts: " + ", ".join(f"{k} {v}" for k, v in kinds.most_common()) + "\n",
        "## Best candidates to reuse for a product-teardown report\n\nScore = P(teardown template) x P(polished). Probabilities are the model's, not calibrated.\n",
        "| score | kind | diagram | archetype | path |\n|---|---|---|---|---|",
    ]
    md += [
        f"| {(o['teardown_template'] or 0) * (o['polished'] or 0):.2f} | {o['kind']} | {o['diagram']:.2f} | {o['archetype']} | {o['path']} |"
        for o in top
    ]
    (DOCS / "html-artifact-reuse.md").write_text("\n".join(md) + "\n")
    print(len(ok), "classified;", dict(kinds))


if __name__ == "__main__":
    main()
