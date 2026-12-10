"""Decision-model reader over claims: the axis block, quote support and lens terms, with two judges and a cache.

One request per claim carries one choice question per bank question. Judge A (default pplx-decider) answers every
selected claim; judge B (default gemini-decision-1) answers the claims A was unsure about, disagreed with the Sonnet
assignment on, or gave a lens term (`only=escalated`), or every selected claim (`judge=both`). Answers cache under
`cache_dir/<bank sha>/<claim>.<judge>.json` and are never asked twice, so a capped or killed run resumes; the payload is
capped before it is sent. `send=false` prints the plan and spends nothing.

The quote is located in its page ignoring case (an extractor capitalises a quote that starts mid-sentence), and a claim
with no Sonnet assignment has no `differs_sonnet` reason instead of raising. The bank wording is
`prompts/decide_claims.yml`; the lens options come from the subject's `lenses/*.yml`, so no product name is in code.

Params: subject_file, blocks (Block jsonl + axis.json), claims (dir), assign (dir, optional), lenses, cache_dir, root
(default .), bank (default the kit's prompts), judge_a, judge_b, only (all|escalated), judge (a|b|both), workers,
cap, cap_usd (required to send), send, base_url, api_key_env, window, conf_below, transport (tests stub it).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import yaml

from teardown_kit import usage
from teardown_kit.contracts import (
    Assignment,
    Block,
    Claim,
    ClaimCell,
    ClaimReview,
    ClaimTag,
)
from teardown_kit.providers.parallel_decisions import (
    HttpError,
    _post,
    _urllib_transport,
)
from teardown_kit.registry import DryRun, register
from teardown_kit.subject import context

PROMPT = Path(__file__).parent.parent / "prompts" / "decide_claims.yml"
URL = "https://openrouter.ai/api/alpha/decisions"
JUDGE = {"a": "perplexity/pplx-decider-v1.2", "b": "google/gemini-decision-1"}
PRICE = {
    "a": 2e-8,
    "b": 1e-7,
}  # $ per input token, from the model pages (2026-12-09); reported cost overrides
BYTES_PER_TOKEN = (
    4  # shortcut: a guess for the plan; `dry` prints the measured ratio after a run
)
CONF_BELOW = 0.5
WINDOW = 300
IMG = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def _one(s) -> str:
    return " ".join(str(s).split())


def clean(s: str, alt: bool = False) -> str:
    """Page markdown as plain text: links keep their text, images are dropped (or keep their alt), space collapses."""
    return re.sub(
        r"\s+", " ", LINK.sub(r"\1", IMG.sub(r"\1" if alt else "", s))
    ).strip()


def load_blocks(path: Path) -> tuple[list[Block], dict]:
    d = Path(path)
    blocks = [
        Block.model_validate_json(ln)
        for f in sorted(d.glob("*.jsonl"))
        for ln in f.read_text().splitlines()
        if ln.strip()
    ]
    meta = (
        json.loads((d / "axis.json").read_text()) if (d / "axis.json").exists() else {}
    )
    return blocks, meta


def lens_terms(lenses: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for f in sorted(Path(lenses).glob("*.yml")):
        d = yaml.safe_load(f.read_text()) or {}
        out[d.get("lens") or f.stem] = d
    return out


def term_text(t: dict) -> str:
    ui = _one((t.get("ui_signature") or "").split(";")[0])
    if len(ui) > 150:
        ui = ui[:150].rsplit(" ", 1)[0] + "…"
    return f"{_one(t['name'])}: {_one(t['definition'])} In a product: {ui}"


def build_bank(
    p: dict, blocks: list[Block], meta: dict, lenses: dict[str, dict]
) -> dict:
    """{version, sha, keys, questions}. Ids are the bank's keys; `q1..qn` are what the API sees."""
    tpl = yaml.safe_load(PROMPT.read_text())
    stages = {
        b.id: f"{b.position}. {b.name}: {_one(next((x.get('definition', '') for x in meta.get('blocks', []) if x.get('id') == b.id), ''))}"
        for b in blocks
    }
    q: dict[str, dict] = {
        "block": {
            "type": "choice",
            "instructions": tpl["block"].format(
                axis=_one(meta.get("axis") or p["axis"]), subject=p["subject"]
            ),
            "criteria": {**stages, "none": tpl["block_none"].strip()},
        },
        "supports": {
            "type": "choice",
            "instructions": tpl["supports"].strip(),
            "criteria": tpl["supports_options"],
        },
    }
    for lens, d in lenses.items():
        q[lens] = {
            "type": "choice",
            "instructions": tpl["lens"].format(
                title=_one(d["title"]), subject=p["subject"]
            ),
            "criteria": {
                **{t["id"]: term_text(t) for t in d["terms"]},
                "none": tpl["lens_none"].strip(),
            },
        }
    sha = hashlib.sha256(
        json.dumps(
            [tpl["state"], p["window"], p["subject"], q], sort_keys=True
        ).encode()
    ).hexdigest()[:12]
    return {
        "version": 1,
        "sha": sha,
        "keys": {k: f"q{i}" for i, k in enumerate(q, 1)},
        "questions": q,
        "state": tpl["state"],
        "tpl": tpl,
    }


def _page(root: Path, path: str) -> str | None:
    f = root / path
    return f.read_text(errors="replace") if f.is_file() else None


def around(c: Claim, root: Path, window: int) -> tuple[str, str] | None:
    """The page text each side of the quote, cut at word edges; None when the quote is not in the page. Case-insensitive,
    as the kit's grounding rule is."""
    for alt in (False, True):
        text = _page(root, c.source_file)
        if text is None:
            return None
        p, q = clean(text, alt), clean(c.quote, alt)
        if m := re.search(re.escape(q), p, re.IGNORECASE):
            i, j = m.span()
            break
    else:
        return None
    before, after = p[max(0, i - window) : i], p[j : j + window]
    if i > window:
        before = before.partition(" ")[2]
    if len(p) > j + window:
        after = after.rpartition(" ")[0]
    return before, after


def state_for(c: Claim, bank: dict, p: dict) -> str:
    ctx = around(c, p["root"], p["window"])
    where = (
        'Page text before the quote: "…{}"\nPage text after the quote: "{}…"'.format(
            *ctx
        )
        if ctx
        else "The quote could not be found in the page text, so no surrounding text is given."
    )
    return bank["state"].format(
        subject=p["subject"],
        description=p["description"],
        url=c.source_url,
        claim=c.open_code,
        quote=c.quote,
        where=where,
    )


def body(c: Claim, model: str, bank: dict, p: dict) -> dict:
    return {
        "model": model,
        "state": state_for(c, bank, p),
        "questions": {bank["keys"][k]: v for k, v in bank["questions"].items()},
    }


def parse(resp: dict, bank: dict) -> tuple[dict, list[str]]:
    """{question: {choice, p, conf, probs}}, flags. A refusal, a missing answer or an unknown option is a flag, never a
    value; conf = (max p - 1/n) / (1 - 1/n)."""
    out: dict[str, dict] = {}
    flags: list[str] = []
    for qid, key in bank["keys"].items():
        a = (resp.get("answers") or {}).get(key) or {}
        n = len(bank["questions"][qid]["criteria"])
        if a.get("type") == "refusal":
            flags.append(f"refusal:{qid}")
        elif (
            a.get("type") != "choice"
            or a.get("choice") not in bank["questions"][qid]["criteria"]
        ):
            flags.append(f"missing:{qid}")
        else:
            probs = a.get("probabilities") or {}
            p = max(probs.values()) if probs else a.get("confidence")
            conf = 0.0 if p is None else (p - 1 / n) / (1 - 1 / n)
            out[qid] = {"choice": a["choice"], "p": p, "conf": conf, "probs": probs}
    return out, flags


def _cache_path(p: dict, bank: dict, cid: str, judge: str) -> Path:
    return Path(p["cache_dir"]) / bank["sha"] / f"{cid}.{judge}.json"


def _cached(p: dict, bank: dict, cid: str, judge: str) -> dict | None:
    f = _cache_path(p, bank, cid, judge)
    if not f.exists():
        return None
    try:
        row = json.loads(f.read_text())
        return row if row.get("answers") is not None else None
    except ValueError:  # a half-written file from a killed run
        return None


def _store(p: dict, bank: dict, cid: str, judge: str, row: dict) -> None:
    f = _cache_path(p, bank, cid, judge)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(row))
    tmp.replace(
        f
    )  # one writer per (claim, judge): the path is unique, the replace is atomic


class Spend:
    """Request and dollar caps of one run; a request is reserved at its estimated cost before it is sent."""

    def __init__(self, cap: int | None, cap_usd: float):
        self.cap, self.cap_usd = cap, cap_usd
        self.sent, self.spent, self.flying, self.k, self.stopped = 0, 0.0, 0.0, 1.0, ""
        self.lock = threading.Lock()

    def reserve(self, est: float) -> str:
        with self.lock:
            if not self.stopped:
                if self.cap is not None and self.sent >= self.cap:
                    self.stopped = "cap"
                elif self.spent + self.flying + est * self.k > self.cap_usd:
                    self.stopped = "cap_usd"
                else:
                    self.sent += 1
                    self.flying += est * self.k
            return self.stopped

    def settle(self, est: float, cost: float | None, abort: bool = False) -> None:
        with self.lock:
            self.flying -= est * self.k
            self.spent += est if cost is None else cost
            if cost and est:
                self.k = max(self.k, cost / est)
            if abort:
                self.stopped = self.stopped or "aborted"


def reasons(row: dict | None, sonnet: str | None) -> list[str]:
    """Why judge B re-asks a claim: A is unsure, A's block is not the Sonnet one, or A proposes a lens term."""
    if not row:
        return []
    ans, why = row["answers"], []
    if row.get("flags") or any(a["conf"] < CONF_BELOW for a in ans.values()):
        why.append("unsure")
    if sonnet is not None and ans.get("block", {}).get("choice") != sonnet:
        why.append("differs_sonnet")
    if any(
        a.get("choice") != "none"
        for k, a in ans.items()
        if k not in ("block", "supports")
    ):
        why.append("lens_tag")
    return why


def _sonnet(assign: Path | None) -> dict[str, str]:
    if not assign or not Path(assign).exists():
        return {}
    rows = [
        Assignment.model_validate_json(ln)
        for f in sorted(Path(assign).glob("*.jsonl"))
        for ln in f.read_text().splitlines()
        if ln.strip()
    ]
    return {
        a.claim_id: ("none" if a.block_id == "unmapped" else a.block_id) for a in rows
    }


def _cell(a: dict | None, b: dict | None) -> ClaimCell:
    pa, pb = (a or {}).get("p"), (b or {}).get("p")
    ca, cb = (a or {}).get("conf"), (b or {}).get("conf")
    if a and b and a["choice"] == b["choice"]:
        return ClaimCell(
            status="agree",
            value=a["choice"],
            a=a["choice"],
            b=b["choice"],
            p_a=pa,
            p_b=pb,
            conf_a=ca,
            conf_b=cb,
        )
    if a and b:
        return ClaimCell(
            status="judges_differ",
            a=a["choice"],
            b=b["choice"],
            p_a=pa,
            p_b=pb,
            conf_a=ca,
            conf_b=cb,
        )
    if a:
        return ClaimCell(
            status="a_only", value=a["choice"], a=a["choice"], p_a=pa, conf_a=ca
        )
    if b:
        return ClaimCell(
            status="b_only", value=b["choice"], b=b["choice"], p_b=pb, conf_b=cb
        )
    return ClaimCell(status="unanswered")


def review(
    c: Claim, bank: dict, a: dict | None, b: dict | None, sonnet: dict[str, str]
) -> ClaimReview:
    cells = {
        q: _cell(
            (a or {}).get("answers", {}).get(q), (b or {}).get("answers", {}).get(q)
        )
        for q in bank["questions"]
    }
    tags = [
        ClaimTag(
            lens=q,
            term=v.value,
            strong=min(v.conf_a or 0, v.conf_b or 0) >= CONF_BELOW,
            p_a=v.p_a,
            p_b=v.p_b,
        )
        for q, v in cells.items()
        if q not in ("block", "supports")
        and v.status == "agree"
        and v.value
        and v.value != "none"
    ]
    return ClaimReview(
        claim_id=c.id,
        bank=bank["sha"],
        sonnet=sonnet.get(c.id),
        cells=cells,
        lens_tags=tags,
        flags=[*(a or {}).get("flags", []), *(b or {}).get("flags", [])],
    )


@register("judge_claims", "decide_claims", inp=Claim, out=ClaimReview, version="1")
def decide_claims(recs: list[Claim], params: dict) -> list[ClaimReview]:
    p = dict(params)
    p["root"] = Path(p.get("root", "."))
    p["window"] = int(p.get("window", WINDOW))
    send = str(p.get("send", "false")).lower() == "true"
    ctx = (
        context(Path(p.get("subject_file", "subject.yml")).read_text())
        if Path(p.get("subject_file", "subject.yml")).exists()
        else {
            "subject": p.get("subject", "the subject"),
            "description": "",
            "axis": p.get("axis", ""),
            "homepage": "",
        }
    )
    p.update(
        subject=ctx["subject"],
        description=f", {ctx['description']}" if ctx["description"] else "",
        axis=ctx["axis"],
    )
    blocks, meta = load_blocks(Path(p["blocks"]))
    lenses = lens_terms(Path(p["lenses"]))
    bank = build_bank(p, blocks, meta, lenses)
    claims = {c.id: c for c in recs}
    sonnet = _sonnet(Path(p["assign"]) if p.get("assign") else None)
    judge_a = p.get("judge_a", JUDGE["a"])
    judge_b = p.get("judge_b", JUDGE["b"])
    only, which = p.get("only", "all"), p.get("judge", "both")
    models = {
        "a": judge_a,
        "b": judge_b,
    }
    if which not in ("a", "b", "both"):
        raise ValueError("judge is a, b or both")
    p["cache_dir"] = str(p.get("cache_dir") or f"evidence/judge-claims/{bank['sha']}")

    def cached(judge: str) -> dict[str, dict]:
        return {
            c.id: row
            for c in recs
            if (row := _cached(p, bank, c.id, judge)) is not None
        }

    A, B = cached("a"), cached("b")
    if only == "escalated":
        if which != "b":
            raise ValueError("only=escalated re-asks judge B: use judge=b")
        ids = sorted(
            (c for c in claims if c in A and reasons(A[c], sonnet.get(c))),
            key=lambda c: A[c]["answers"].get("block", {}).get("conf", -1),
        )
    else:
        ids = sorted(claims)
    jobs = [
        (c, j)
        for j in ("a", "b")
        if which in (j, "both")
        for c in ids
        if (A if j == "a" else B).get(c) is None
    ]
    size = {c: len(json.dumps(body(claims[c], judge_a, bank, p))) for c in ids}
    selected = len(ids) * len([j for j in "ab" if which in (j, "both")])
    print(
        f"bank {bank['sha']}: {len(ids)} claims selected, {len(jobs)} requests to send "
        f"({selected - len(jobs)} already answered), api_key {'set' if os.environ.get(p.get('api_key_env', 'OPENROUTER_API_KEY')) else 'absent'}",
        file=sys.stderr,
    )
    if not send:
        for j in "ab":
            if which in (j, "both"):
                n = sum(1 for c, jj in jobs if jj == j)
                est = sum(
                    PRICE[j] * size[c] / BYTES_PER_TOKEN for c, jj in jobs if jj == j
                )
                print(
                    f"  judge {j} {models[j]}: {n} requests, ~${est:.4f}",
                    file=sys.stderr,
                )
        raise DryRun()

    cap_usd = p.get("cap_usd")
    if cap_usd is None:
        raise ValueError("send=true needs cap_usd: a paid run is never uncapped")
    key = os.environ.get(p.get("api_key_env", "OPENROUTER_API_KEY"), "")
    if not key and "transport" not in p:
        raise RuntimeError(
            f"{p.get('api_key_env', 'OPENROUTER_API_KEY')} not set (run under your secrets wrapper)"
        )
    spend = Spend(int(p["cap"]) if p.get("cap") else None, float(cap_usd))
    transport = p.get("transport") or _urllib_transport
    hdr = {"Authorization": f"Bearer {key}"}
    failed: Counter = Counter()

    def work(job):
        cid, j = job
        model = models[j]
        b = body(claims[cid], model, bank, p)
        est = PRICE[j] * len(json.dumps(b)) / BYTES_PER_TOKEN
        if why := spend.reserve(est):
            return job, why, None
        try:
            resp, secs = _post(
                transport,
                p.get("base_url", URL),
                hdr,
                b,
                float(p.get("timeout", 120)),
                int(p.get("retries", 4)),
            )
        except HttpError as e:
            spend.settle(est, 0.0, abort=e.status in (401, 402, 403))
            return job, f"http{e.status}", None
        except OSError as e:
            spend.settle(est, 0.0)
            return job, f"network:{type(e).__name__}", None
        spend.settle(est, (resp.get("usage") or {}).get("cost"))
        answers, flags = parse(resp, bank)
        row = {
            "claim": cid,
            "judge": j,
            "model": model,
            "bank": bank["sha"],
            "answers": answers,
            "flags": flags,
            "usage": resp.get("usage"),
            "secs": round(secs, 2),
        }
        _store(p, bank, cid, j, row)
        usage.record(
            "decide_claims",
            model,
            cost_usd=(resp.get("usage") or {}).get("cost"),
            input_tokens=(resp.get("usage") or {}).get("input_tokens") or 0,
            seconds=secs,
        )
        return job, "", row

    ran = 0
    not_sent = Counter()
    if jobs:
        with ThreadPoolExecutor(max(1, int(p.get("workers", 4)))) as ex:
            for f in as_completed([ex.submit(work, j) for j in jobs]):
                (cid, j), why, row = f.result()
                if row is None:
                    if why in ("cap", "cap_usd", "aborted"):
                        not_sent[why] += 1
                    else:
                        failed[why.split(":")[0]] += 1
                    continue
                (A if j == "a" else B)[cid] = row
                ran += 1
    print(
        f"asked {ran}, failed {dict(failed)}, not sent {dict(not_sent)}; spend this run ${spend.spent:.4f}",
        file=sys.stderr,
    )

    out = []
    for c in sorted(claims):
        a, b = _cached(p, bank, c, "a"), _cached(p, bank, c, "b")
        if a is None and b is None:
            continue  # never asked (not selected, or the cap stopped it): no row, not a guess
        out.append(review(claims[c], bank, a, b, sonnet))
    return out
