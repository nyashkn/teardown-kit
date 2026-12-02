"""Parallel Decisions provider: judge stage, Question -> Verdict, grounded in the live web. Leaf: registers on import.

POST {base_url}/v1/decisions, header x-api-key (env PARALLEL_API_KEY; never logged). Verified against
docs.parallel.ai 2026-11-30: <=100 questions per request sharing one evidence set, one entity (`state`) per request,
citations are per request (not per answer), `refusal` is a normal 200 answer, 600 requests/min, ~$1 per 1,000 requests.
The SDK (parallel-web 1.5.0) has no decisions resource, so this speaks HTTP directly via urllib.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from teardown_kit import usage
from teardown_kit.contracts import Question, Verdict
from teardown_kit.registry import register

_sleep = time.sleep  # patched in tests


class HttpError(Exception):
    def __init__(self, status: int, body: str = "", retry_after: float | None = None):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status, self.retry_after = status, retry_after


def _urllib_transport(url: str, headers: dict, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        url, json.dumps(body).encode(), {**headers, "Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        ra = e.headers.get("Retry-After")
        raise HttpError(
            e.code, e.read().decode("utf-8", "replace"), float(ra) if ra else None
        ) from None


def _api_question(q: Question) -> dict:
    if q.type == "noul":
        return {"type": "noul", "instructions": q.instructions}
    if not q.options:
        raise ValueError(f"question {q.id!r} is type {q.type} but has no options")
    # score: options are the ordered levels (index 0 = lowest); choice: option text is its own description
    crit = {o: o for o in q.options} if q.type == "choice" else list(q.options)
    return {"type": q.type, "instructions": q.instructions, "criteria": crit}


def _verdict(qid: str, ans: dict | None, cites: list[str]) -> Verdict:
    base = {"question_id": qid, "provider": "parallel_decisions", "citations": cites}
    if (
        not ans or ans.get("type") == "refusal"
    ):  # missing key is treated as refusal, never a guess
        return Verdict(**base, refusal=True)
    t = ans["type"]
    if t == "noul":
        return Verdict(**base, answer=ans["noul"])
    conf = ans.get("confidence")
    if t == "choice":
        # no model-reported confidence -> fall back to the probability of the selected option
        return Verdict(
            **base,
            answer=ans["choice"],
            confidence=conf
            if conf is not None
            else ans["probabilities"].get(ans["choice"]),
        )
    return Verdict(**base, answer=ans["score"], confidence=conf)


def _post(transport, url, headers, body, timeout, retries) -> tuple[dict, float]:
    """Retry 429/5xx with Retry-After (else 2**n s). Returns (response, seconds of the successful call)."""
    for attempt in range(retries + 1):
        t0 = time.monotonic()
        try:
            return transport(url, headers, body, timeout), time.monotonic() - t0
        except HttpError as e:
            if e.status not in (429, 500, 502, 503, 504) or attempt == retries:
                raise
            _sleep(e.retry_after if e.retry_after is not None else 2**attempt)
    raise AssertionError("unreachable")  # pragma: no cover


@register("judge", "parallel_decisions", inp=Question, out=Verdict, version="1")
def parallel_decisions(recs: list[Question], params: dict) -> list[Verdict]:
    """Questions -> Verdicts. Questions with identical `state` share a request, chunked by `batch` (API max 100; default 1).

    Params: base_url (https://api.parallel.ai), batch (100), timeout (60), retries (4), api_key_env
    (PARALLEL_API_KEY), transport (callable(url, headers, body, timeout) -> dict; tests stub it), raw_dir (save each raw
    response + latency, for cost/latency accounting), location / after_date / include_excerpts (-> advanced_settings).
    Default batch=1: live test 2026-11-30 showed that one shared evidence set across mixed topics changed 5 of 9
    answers vs one question per request (see docs/friction-log.md). Citations are also per request, not per answer.
    """
    base = params.get("base_url", "https://api.parallel.ai").rstrip("/")
    batch, timeout, retries = (
        int(params.get("batch", 1)),
        float(params.get("timeout", 60)),
        int(params.get("retries", 4)),
    )
    transport = params.get("transport") or _urllib_transport
    key = os.environ.get(params.get("api_key_env", "PARALLEL_API_KEY"), "")
    if not key and "transport" not in params:
        raise RuntimeError("PARALLEL_API_KEY not set (run under infisical-kuze-prod)")
    adv = {
        k: v
        for k in ("location", "after_date", "include_excerpts")
        if (v := params.get(k)) is not None
    }
    if isinstance(adv.get("include_excerpts"), str):
        adv["include_excerpts"] = adv["include_excerpts"].lower() == "true"

    by_state: dict[str, list[Question]] = {}
    for q in recs:
        by_state.setdefault(json.dumps(q.state, sort_keys=True), []).append(q)
    raw_dir = Path(params["raw_dir"]) if params.get("raw_dir") else None
    out: dict[str, Verdict] = {}
    n = 0
    for state_json, qs in by_state.items():
        for i in range(0, len(qs), batch):
            chunk = qs[i : i + batch]
            keys = {
                f"q{j}": q for j, q in enumerate(chunk)
            }  # API keys allow [A-Za-z0-9_-] only
            body = {
                "state": json.loads(state_json),
                "questions": {k: _api_question(q) for k, q in keys.items()},
            }
            if adv:
                body["advanced_settings"] = adv
            resp, secs = _post(
                transport,
                f"{base}/v1/decisions",
                {"x-api-key": key},
                body,
                timeout,
                retries,
            )
            # list price 1 USD per 1,000 requests (docs/friction-log.md), not an invoice
            usage.record(
                "parallel_decisions", "decisions", cost_usd=0.001, seconds=secs
            )
            cites = list(dict.fromkeys(c["url"] for c in resp.get("citations", [])))
            for k, q in keys.items():
                out[q.id] = _verdict(q.id, resp.get("answers", {}).get(k), cites)
            if raw_dir:
                raw_dir.mkdir(parents=True, exist_ok=True)
                (raw_dir / f"call{n:03d}.json").write_text(
                    json.dumps(
                        {"seconds": round(secs, 2), "request": body, "response": resp},
                        indent=1,
                    )
                )
            n += 1
    return [out[q.id] for q in recs]
