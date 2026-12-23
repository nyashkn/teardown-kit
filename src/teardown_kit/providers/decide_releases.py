"""Decision models over release-log questions, with a gzip JSONL cache and a hard dollar cap. Leaf: registers on import.

A request whose body is already in the cache is never sent again. The cap counts what the cache says was spent plus
this run, and each request is reserved at its estimated cost before it is sent. `send=false` prints the plan and spends
nothing.

Params: cache (path), cap_usd (required to send), send, workers, api_key_env, base_url, transport (tests stub it).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from teardown_kit import usage
from teardown_kit.contracts import DecisionRequest, DecisionRow
from teardown_kit.providers.decide_claims import URL, Spend
from teardown_kit.providers.parallel_decisions import (
    HttpError,
    _post,
    _urllib_transport,
)
from teardown_kit.registry import DryRun, register

PRICE = 1e-7  # $ per input token: the dearer judge list price, so the reserve errs high; reported cost overrides
BYTES_PER_TOKEN = 3.8


def _key(body: dict) -> str:
    return hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _compact(answers: dict) -> dict:
    """Keep the choice and the probabilities (3 decimals), drop the rest of each answer."""
    out = {}
    for k, a in answers.items():
        if "noul" in a:
            out[k] = {"noul": round(a["noul"], 3)}
        elif "choice" in a:
            out[k] = {
                "choice": a["choice"],
                "probabilities": {
                    o: round(p, 3) for o, p in (a.get("probabilities") or {}).items()
                },
            }
    return out


@register(
    "judge_releases",
    "decide_releases",
    inp=DecisionRequest,
    out=DecisionRow,
    version="1",
)
def decide_releases(recs: list[DecisionRequest], params: dict) -> list[DecisionRow]:
    cache = Path(params["cache"])
    rows = []
    if cache.is_file():
        with gzip.open(cache, "rt") as f:
            rows = [json.loads(ln) for ln in f if ln.strip()]
    done = {r["key"] for r in rows}
    spent = sum(r.get("cost") or 0 for r in rows)
    todo = [(r, k) for r in recs if (k := _key(r.body)) not in done]
    size = sum(len(json.dumps(r.body)) for r, _ in todo)
    print(
        f"{len(recs)} requests, {len(todo)} to send, at most ~${PRICE * size / BYTES_PER_TOKEN:.4f}; "
        f"spent so far ${spent:.4f}",
        file=sys.stderr,
    )
    if str(params.get("send", "false")).lower() != "true":
        raise DryRun()
    if not todo:
        return []
    if params.get("cap_usd") is None:
        raise ValueError("send=true needs cap_usd: a paid run is never uncapped")
    env = params.get("api_key_env", "OPENROUTER_API_KEY")
    key = os.environ.get(env, "")
    if not key and "transport" not in params:
        raise RuntimeError(f"{env} not set (run under your secrets wrapper)")
    spend = Spend(None, float(params["cap_usd"]) - spent)
    transport = params.get("transport") or _urllib_transport
    hdr = {"Authorization": f"Bearer {key}"}

    def work(job):
        req, k = job
        est = PRICE * len(json.dumps(req.body)) / BYTES_PER_TOKEN
        if why := spend.reserve(est):
            return why, None
        try:
            resp, secs = _post(
                transport, params.get("base_url", URL), hdr, req.body, 120.0, 4
            )
        except HttpError as e:
            spend.settle(est, 0.0, abort=e.status in (401, 402, 403))
            return f"HTTP {e.status}", None
        except OSError as e:
            spend.settle(est, 0.0)
            return type(e).__name__, None
        u = resp.get("usage") or {}
        spend.settle(est, u.get("cost"))
        if not resp.get("answers"):
            return "no answers", None
        usage.record(
            "decide_releases",
            req.body["model"],
            cost_usd=u.get("cost"),
            input_tokens=u.get("input_tokens") or u.get("prompt_tokens") or 0,
            seconds=secs,
        )
        return "", DecisionRow(
            **req.meta,
            key=k,
            model=req.body["model"],
            cost=u.get("cost") or 0,
            tokens=u.get("input_tokens") or u.get("prompt_tokens"),
            answers=_compact(resp["answers"]),
        )

    out, failed = [], {}
    with ThreadPoolExecutor(max(1, int(params.get("workers", 8)))) as ex:
        for f in as_completed([ex.submit(work, j) for j in todo]):
            why, row = f.result()
            if row is None:
                failed[why] = failed.get(why, 0) + 1
                continue
            # one gzip member per row: a killed run leaves a readable cache
            with gzip.open(cache, "at") as fh:
                fh.write(row.model_dump_json() + "\n")
            out.append(row)
    print(
        f"asked {len(out)}, not answered {failed}; spend this run ${spend.spent:.4f}",
        file=sys.stderr,
    )
    return out
