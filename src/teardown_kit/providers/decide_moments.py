"""Moments question bank: moments (Screen or Clip -> Moment). Leaf: registers on import. ADR 0009.

One request per item (OpenRouter POST /api/alpha/decisions) carries EVERY question of a YAML bank (`bank`: optional
`context` text, then `questions`: id, type noul|choice|score, text, options). The bank decides what is asked; no
question is in code. An item is an image (a Screen: data URL, detail=high), a clip (a Clip with a local mp4: a
`data:video/mp4;base64` url) or a whole video (a Clip with no file: its public url, which Google fetches). Each
answer is {value, confidence, model}: choice -> option key, noul -> P(true), score -> expected level. A refusal or a
missing answer is flagged, never guessed. A clip's answers are per clip, not per moment inside it.

Uncertain answers (noul within [noul_low, noul_high], choice or score confidence under conf_below) are re-asked once
with `escalate_to`, only those questions; the stronger model's answer replaces the first one, and a refusal from it
leaves the first answer in place. `cap` (requests) and `cap_usd` (reported spend) stop sending and say so on stderr;
the items not reached carry the flag not_sent:cap. An item answered for the same bank hash (and the same file) is kept
in `cache_dir` and not asked again unless the run is forced (`--force`). NOTHING IS SENT unless send=true: without it
(or with dry_run=true) the provider only prints the plan: request count, payload bytes, estimated cost, escalation rule.
The key (OPENROUTER_API_KEY, run under infisical-kn-personal-dev) goes in a header and is never logged.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from teardown_kit import usage
from teardown_kit.contracts import Clip, Moment, MomentAnswer, Origin, Screen
from teardown_kit.providers.gemini_decisions import MIME, OPENERS, preamble
from teardown_kit.providers.parallel_decisions import (
    HttpError,
    _post,
    _urllib_transport,
)
from teardown_kit.registry import DryRun, register

QID = re.compile(
    r"^[A-Za-z0-9_-]{1,64}$"
)  # the question keys Gemini Decision 1 accepts
RETRYABLE = (
    408,
    429,
)  # with every 5xx: not the item's fault, so asked again on the next run
LABEL = {"image": "IMAGE:", "clip": "CLIP:", "video": "VIDEO:"}
# Measured 2026-12-09 on google/gemini-decision-1: a 79 s video as a public url took 8,026 input tokens ($0.0008).
TOKENS_PER_SECOND = 100
USD_PER_TOKEN = 1e-7


def load_bank(path: str | Path) -> dict:
    """{"context": str, "questions": [{id, type, payload}], "sha": 12 hex chars}; ValueError names the bad question."""
    raw = yaml.safe_load(Path(path).read_text())
    items = raw.get("questions") if isinstance(raw, dict) else None
    if not items or not isinstance(items, list):
        raise ValueError(f"{path}: need a mapping with a non-empty 'questions' list")
    qs: list[dict] = []
    for q in items:
        q = q if isinstance(q, dict) else {}
        qid, kind, opts = str(q.get("id", "")), q.get("type"), q.get("options")
        text = str(q.get("text") or "").strip()
        if not QID.match(qid) or any(x["id"] == qid for x in qs):
            raise ValueError(
                f"{path}: question id {qid!r} must be unique, 1-64 of A-Za-z0-9_-"
            )
        if kind not in ("noul", "choice", "score") or not text:
            raise ValueError(
                f"{path}: question {qid!r} needs type noul|choice|score and text"
            )
        payload: dict = {"type": kind, "instructions": text}
        if kind == "choice":
            if not (
                isinstance(opts, dict)
                and len(opts) > 1
                and all(isinstance(k, str) for k in opts)
            ):
                raise ValueError(
                    f"{path}: choice {qid!r} needs 2+ options (key: description; quote yes/no/on/off)"
                )
            payload["criteria"] = {k: str(v).strip() for k, v in opts.items()}
        elif kind == "score":
            if not (isinstance(opts, list) and len(opts) > 1):
                raise ValueError(
                    f"{path}: score {qid!r} needs 2+ ordered level descriptions"
                )
            payload["criteria"] = [str(v).strip() for v in opts]
        elif opts:
            # YAML reads a bare true/false key as a boolean; str().lower() undoes that
            crit = (
                {str(k).lower(): str(v).strip() for k, v in opts.items()}
                if isinstance(opts, dict)
                else {}
            )
            if set(crit) != {"true", "false"}:
                raise ValueError(
                    f"{path}: noul {qid!r} options need exactly true and false"
                )
            payload["criteria"] = crit
        qs.append({"id": qid, "type": kind, "payload": payload})
    ctx = str(raw.get("context") or "").strip()
    canon = json.dumps([ctx, {q["id"]: q["payload"] for q in qs}], sort_keys=True)
    return {
        "context": ctx,
        "questions": qs,
        "sha": hashlib.sha256(canon.encode()).hexdigest()[:12],
    }


def fixed_tokens(path: str | Path) -> int:
    """About how many tokens the bank's text adds to every request (characters / 4: an estimate)."""
    bank = load_bank(path)
    return len(json.dumps([bank["context"], _payload(bank["questions"])])) // 4


def load_origins(spec: str | None) -> dict[str, Origin]:
    """{url: origin} from comma-separated JSONL files or dirs of records with url and origin (SourceDoc, Seed)."""
    out: dict[str, Origin] = {}
    for part in (x.strip() for x in str(spec or "").split(",")):
        if not part:
            continue
        p = Path(part)
        for f in sorted(p.glob("*.jsonl")) if p.is_dir() else [p]:
            for ln in f.read_text().splitlines():
                d = json.loads(ln) if ln.strip() else {}
                if d.get("url") and d.get("origin") in ("vendor", "third_party"):
                    out[d["url"]] = d["origin"]
    return out


def _read(resp: dict, questions: list[dict], model: str, prefix: str):
    """(answers, flags): a refusal, a missing answer or one of the wrong type is a flag, never a value."""
    answers: dict[str, MomentAnswer] = {}
    flags: list[str] = []
    for q in questions:
        a = (resp.get("answers") or {}).get(q["id"]) or {}
        if a.get("type") == "refusal":
            flags.append(f"{prefix}refusal:{q['id']}")
        elif a.get("type") != q["type"] or a.get(q["type"]) is None:
            flags.append(f"{prefix}missing:{q['id']}")
        else:
            conf = a.get("confidence")
            if conf is None and q["type"] == "choice":
                conf = (a.get("probabilities") or {}).get(a["choice"])
            answers[q["id"]] = MomentAnswer(
                value=a[q["type"]], confidence=conf, model=model
            )
    return answers, flags


def _uncertain(a: MomentAnswer, kind: str, p: dict) -> bool:
    if kind == "noul":
        return p["noul_low"] <= a.value <= p["noul_high"]
    return a.confidence is None or a.confidence < p["conf_below"]


class _Run:
    """What the worker threads of one provider call share: the request budget, the spend and the outcome counts."""

    def __init__(self, p: dict):
        self.cap, self.cap_usd = p["cap"], p["cap_usd"]
        self.sent = self.ok = self.failed = 0
        self.spent = 0.0
        self.stopped = ""  # cap | cap_usd | aborted; once set, nothing more is sent
        self.first_error = ""
        self.lock = threading.Lock()

    def reserve(self) -> str:
        """'' and one request counted, or the reason nothing more is sent."""
        with self.lock:
            if not self.stopped:
                if self.cap is not None and self.sent >= self.cap:
                    self.stopped = "cap"
                elif self.cap_usd is not None and self.spent >= self.cap_usd:
                    self.stopped = "cap_usd"
                else:
                    self.sent += 1
            return self.stopped

    def failure(self, why: str, abort: bool = False) -> None:
        with self.lock:
            self.failed += 1
            self.first_error = self.first_error or why
            if abort:
                self.stopped = self.stopped or "aborted"


def _kind(s: Screen | Clip) -> str:
    """image (a Screen), clip (a Clip with a local mp4) or video (a Clip with none: sent by its public url)."""
    return "image" if isinstance(s, Screen) else ("clip" if s.file else "video")


def _b64_len(f: Path) -> int:
    return 4 * ((f.stat().st_size + 2) // 3)


def _check(s: Screen | Clip, kind: str, p: dict) -> str:
    """'' when the item can be sent, else the flag why not: no_image, no_clip, too_big:<MB>."""
    if kind == "video":
        return ""
    f = Path(s.file)
    if kind == "image":
        return "" if f.exists() and f.suffix.lower() in MIME else "no_image"
    if not f.exists() or f.suffix.lower() != ".mp4":
        return "no_clip"
    mb = (_b64_len(f) + p["fixed"]["clip"]) / 2**20
    return f"too_big:{mb:.1f}" if mb > p["max_mb"] else ""


def _part(s: Screen | Clip, kind: str) -> dict:
    """The media part of the request's state."""
    if kind == "video":
        return {"type": "video_url", "video_url": {"url": s.url}}
    f = Path(s.file)
    data = base64.b64encode(f.read_bytes()).decode()
    if kind == "clip":
        return {
            "type": "video_url",
            "video_url": {"url": f"data:video/mp4;base64,{data}"},
        }
    mime = MIME[f.suffix.lower()]
    return {
        "type": "image_url",
        "image_url": {"url": f"data:{mime};base64,{data}", "detail": "high"},
    }


def _body(model: str, text: str, part: dict, questions: dict) -> dict:
    return {"model": model, "state": [text, part], "questions": questions}


def _ask(
    model: str, questions: dict, kind: str, part: dict, p: dict, run: _Run
) -> dict | str:
    """The response, or the flag for a request that failed: rejected:400, error:503, error:network."""
    body = _body(model, p["texts"][kind], part, questions)
    try:
        resp, secs = _post(
            p["transport"],
            p["url"],
            {"Authorization": f"Bearer {p['key']}"},
            body,
            p["video_timeout"] if kind != "image" else p["timeout"],
            p["retries"],
        )
    except HttpError as e:
        usage.record("decide_moments", model, failed=1)
        # auth or credit: stop the run rather than flag every item
        auth = e.status in (401, 402, 403)
        run.failure(str(e), abort=auth)
        if auth:
            raise
        why = "error" if e.status in RETRYABLE or e.status >= 500 else "rejected"
        return f"{why}:{e.status}"
    except OSError as e:  # URLError, timeout: the item is asked again next run
        usage.record("decide_moments", model, failed=1)
        run.failure(f"{type(e).__name__}: {e}")
        return "error:network"
    u = resp.get("usage") or {}
    usage.record(
        "decide_moments",
        model,
        input_tokens=int(u.get("input_tokens") or 0),
        output_tokens=int(u.get("output_tokens") or 0),
        cost_usd=u.get("cost"),
        seconds=secs,
    )
    with run.lock:
        run.ok += 1
        run.spent += u.get("cost") or 0.0
    return resp


def _store(p: dict, bank: dict, s: Screen | Clip) -> Path | None:
    return (
        Path(p["cache_dir"]) / bank["sha"] / f"{s.id}.json" if p["cache_dir"] else None
    )


def _load(path: Path, m: Moment) -> Moment | None:
    """`m` with the answers kept for it, if they are for this bank and this file; else None (ask again)."""
    try:
        c = Moment.model_validate_json(path.read_text())
    except (OSError, ValueError):  # missing, or half-written by a killed run
        return None
    if (c.bank_sha, c.sha256) != (m.bank_sha, m.sha256):
        return None
    return m.model_copy(update={"answers": c.answers, "flags": c.flags})


def _save(path: Path, m: Moment) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # one temp name per writer: two runs on one cache dir shared `.tmp` and one renamed the other's file away
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(m.model_dump_json())
    # the whole file or none: a run killed mid-write leaves no half answer
    tmp.replace(path)


def _payload(qs: list[dict]) -> dict:
    return {q["id"]: q["payload"] for q in qs}


def _moment(s: Screen | Clip, bank: dict, origins: dict[str, Origin]) -> Moment:
    """The record for an item, before any answer."""
    if isinstance(s, Clip):
        return Moment(
            id=s.id, file=s.file, url=f"{s.url}&t={int(s.start_s)}s", sha256=s.sha256,
            kind="video_clip" if s.file else "video_whole", source_video=s.url, start_s=s.start_s,
            end_s=s.end_s, source_file=s.source_file, origin=s.origin or origins.get(s.url),
            bank_sha=bank["sha"], gap=s.gap,
        )  # fmt: skip
    return Moment(
        id=s.id, file=s.file, url=s.url, kind=s.kind, sha256=s.sha256, source_video=s.source_video,
        t_seconds=s.t_seconds, origin=origins.get(s.source_video or s.url), bank_sha=bank["sha"], gap=s.gap,
    )  # fmt: skip


def _escalatable(m: Moment, q: dict, p: dict) -> bool:
    """An uncertain answer from another model that the escalation model has not already refused or skipped."""
    a = m.answers.get(q["id"])
    tried = {f"escalation_refusal:{q['id']}", f"escalation_missing:{q['id']}"}
    return (
        a is not None
        and a.model != p["escalate_to"]
        and _uncertain(a, q["type"], p)
        and not tried & set(m.flags)
    )


def _escalate(
    m: Moment, kind: str, part: dict, qs: list[dict], p: dict, run: _Run, store
) -> tuple[Moment, str]:
    """The uncertain answers re-asked with escalate_to, and why not if they were not."""
    todo = [q for q in qs if _escalatable(m, q, p)]
    if not todo:
        return m, ""
    if why := run.reserve():
        return m, f"not_escalated:{why}"
    r = _ask(p["escalate_to"], _payload(todo), kind, part, p, run)
    if isinstance(r, str):
        return m, f"not_escalated:{r}"
    new, flags = _read(
        r, todo, p["escalate_to"], "escalation_"
    )  # a refusal keeps the first answer
    m = m.model_copy(
        update={"answers": {**m.answers, **new}, "flags": [*m.flags, *flags]}
    )
    if store:
        _save(store, m)
    return m, ""


def _item(
    s: Screen | Clip, bank: dict, p: dict, run: _Run, origins: dict[str, Origin]
) -> Moment:
    qs = bank["questions"]
    m = _moment(s, bank, origins)
    kind = _kind(s)
    if s.gap or (kind != "video" and not s.file):
        return m
    if flag := _check(s, kind, p):
        return m.model_copy(update={"flags": [flag]})
    store = _store(p, bank, s)
    kept = None if p["force"] or store is None else _load(store, m)
    part: dict = {}  # built once, only when a request is made: it holds the whole file
    if kept is None:
        if why := run.reserve():
            return m.model_copy(update={"flags": [f"not_sent:{why}"]})
        part = _part(s, kind)
        r = _ask(p["model"], _payload(qs), kind, part, p, run)
        if isinstance(r, str):
            return m.model_copy(update={"flags": [r]})
        answers, flags = _read(r, qs, p["model"], "")
        kept = m.model_copy(update={"answers": answers, "flags": flags})
        if store:
            _save(store, kept)
    held = ""
    if p["escalate_to"] and any(_escalatable(kept, q, p) for q in qs):
        part = part or _part(s, kind)
        kept, held = _escalate(kept, kind, part, qs, p, run, store)
    unc = [
        f"uncertain:{q['id']}"
        for q in qs
        if (a := kept.answers.get(q["id"])) and _uncertain(a, q["type"], p)
    ]
    return kept.model_copy(
        update={"flags": [*kept.flags, *unc, *([held] if held else [])]}
    )


def _report(out: list[Moment], run: _Run, p: dict) -> None:
    flags = Counter(f.split(":")[0] for m in out for f in m.flags)
    print(
        f"decide_moments: {len(out)} items, {run.sent} requests ({run.ok} ok, {run.failed} failed), "
        f"reported cost ${run.spent:.4f}",
        file=sys.stderr,
    )
    if flags:
        print(
            "decide_moments: flags "
            + ", ".join(f"{k} {n}" for k, n in sorted(flags.items())),
            file=sys.stderr,
        )
    if run.stopped:
        again = (
            ""
            if p["cache_dir"]
            else " (set cache_dir so answered items are not asked again)"
        )
        print(
            f"decide_moments: STOPPED SENDING at {run.stopped}={p.get(run.stopped)}: {flags['not_sent']} items not sent, "
            f"{flags['not_escalated']} not escalated; run again with a higher {run.stopped}{again}",
            file=sys.stderr,
        )


def _dry_run(
    recs: list[Screen] | list[Clip], bank: dict, p: dict, origins: dict[str, Origin]
) -> None:
    """Print what a real run would send, from file sizes, video lengths and the bank alone."""
    rows: list[
        tuple[str, str, int, float | None]
    ] = []  # id, kind, request bytes, seconds of video
    left: Counter = Counter()
    for s in recs:
        kind = _kind(s)
        if s.gap or (kind != "video" and not s.file):
            left["gap records"] += 1
        elif flag := _check(s, kind, p):
            left[flag.split(":")[0]] += 1
        elif not p["force"] and (store := _store(p, bank, s)) and _load(store, _moment(s, bank, origins)):  # fmt: skip
            left["already answered (cache_dir)"] += 1
        else:
            size = p["fixed"][kind] + (_b64_len(Path(s.file)) if s.file else 0)
            secs = None if isinstance(s, Screen) else (s.end_s or 0) - s.start_s
            rows.append((s.id, kind, size, secs or None))
    n = len(rows)
    first = n if p["cap"] is None else min(n, p["cap"])
    kinds = Counter(k for _, k, _, _ in rows)
    qids = ", ".join(q["id"] for q in bank["questions"])
    print(
        "decide_moments PLAN ONLY: nothing is sent"
        + ("" if p["dry_run"] else " (add --param send=true to send)")
    )
    print(
        f"bank        {p['bank']}  sha {bank['sha']}  {len(bank['questions'])} questions ({qids})"
    )
    print(f"model       {p['model']}  escalate_to {p['escalate_to'] or 'none'}")
    print(
        f"items       {len(recs)} in: {n} to send ("
        + ", ".join(f"{c} {k}" for k, c in sorted(kinds.items()))
        + "); "
        + ", ".join(f"{c} {k}" for k, c in sorted(left.items()))
        if left
        else f"items       {len(recs)} in: {n} to send ("
        + ", ".join(f"{c} {k}" for k, c in sorted(kinds.items()))
        + ")"
    )
    capped = (
        f" (cap {p['cap']}: {n - first} items would not be sent)" if first < n else ""
    )
    extra = (
        f", up to {first} more for escalation"
        if p["escalate_to"]
        else ", no escalation"
    )
    print(f"requests    {first} first pass{capped}{extra}")
    if rows:
        by = sorted(rows, key=lambda x: (x[2], x[0]))
        print(
            f"payload     JSON body per request, bytes: min {by[0][2]:,}  mean {sum(x[2] for x in by) // n:,}  "
            f"max {by[-1][2]:,}  total {sum(x[2] for x in by):,}  (fixed part {min(p['fixed'].values()):,}+: instructions, questions, context)"
        )
        if p["dry_run"] == "verbose":
            for sid, kind, size, _ in rows:
                print(f"  {sid}  {kind:5} {size:>11,}")
        else:
            print("largest     " + "  ".join(f"{x[0]} {x[2]:,}" for x in by[-3:][::-1]))
    video = [(sid, secs) for sid, k, _, secs in rows if k != "image"]
    if video:
        secs_all = sum(s or 0 for _, s in video)
        unknown = sum(1 for _, s in video if not s)
        tokens = secs_all * p["tps"] + len(video) * p["fixed_tokens"]
        over = [sid for sid, s in video if (s or 0) * p["tps"] > p["context"]]
        print(
            f"video cost  {len(video)} requests, {secs_all:,.0f} s of video: ~{tokens / 1e6:.2f}M input tokens, est ${tokens * p['usd_per_token']:.3f} "
            f"({p['tps']:g} tokens per second of video + ~{p['fixed_tokens']:,} of question text per request at ${p['usd_per_token'] * 1e6:g} per million tokens; "
            f"measured: 79 s = 8,026 tokens = $0.0008)"
            + (f"; escalation adds up to {len(video)} more requests at {p['escalate_to']}'s own price (not known here)" if p["escalate_to"] else "")
            + (f"; {unknown} of unknown length not counted" if unknown else "")
        )  # fmt: skip
        if over:
            print(
                f"WARNING     {len(over)} requests exceed the {p['context']:,}-token context: {', '.join(over[:5])}"
            )
    print(
        "escalation  "
        + (
            f"re-ask ONLY the uncertain answers with {p['escalate_to']}, once: noul in [{p['noul_low']}, {p['noul_high']}] "
            f"or choice/score confidence below {p['conf_below']} (or absent); its answer replaces the first, "
            "a refusal from it keeps the first"
            if p["escalate_to"]
            else "off (set escalate_to=<model> to turn it on)"
        )
    )
    by_origin = Counter(_moment(s, bank, origins).origin or "unknown" for s in recs)
    print(
        "origins     "
        + ", ".join(f"{o} {c}" for o, c in sorted(by_origin.items()))
        + ("  (set origins=<SourceDoc or Seed JSONL> to stamp the unknown)" if "unknown" in by_origin else "")
    )  # fmt: skip


@register("moments", "decide_moments", inp=Screen, out=Moment, version="2")
@register("moments", "decide_clips", inp=Clip, out=Moment, version="2")
def decide_moments(recs: list[Screen] | list[Clip], params: dict) -> list[Moment]:
    """Params: bank (YAML question bank; required), send (true: really send; otherwise only the plan is printed),
    model (google/gemini-decision-1), escalate_to (a stronger model; off by default), noul_low (0.3), noul_high
    (0.7), conf_below (0.5), cap (max requests, escalations included, per provider call: run without --shard-by for
    one global cap), cap_usd (stop once the responses report this much spend), cache_dir (required to send: answers
    are kept per item and bank hash, so a capped or killed run resumes without asking again; the runner's --force
    ignores it), max_mb (12: a clip whose request would be bigger is flagged too_big and not sent), origins
    (comma-separated SourceDoc/Seed JSONL files or dirs: url -> vendor | third_party, for Moment.origin), subject
    (names the product in the prompt) and domain (optional), base_url (https://openrouter.ai/api/alpha/decisions),
    api_key_env (OPENROUTER_API_KEY), timeout (120; video_timeout 300), retries (4), concurrency (4), dry_run (true |
    verbose: print the plan even with send=true), tokens_per_second (100), usd_per_token (1e-7), context_tokens
    (262144) for the plan's cost, transport (callable(url, headers, body, timeout) -> dict; tests stub it)."""
    bank = load_bank(params["bank"])
    dry = str(params.get("dry_run", "")).lower()
    dry = dry if dry in ("true", "verbose") else ""
    send = str(params.get("send", "")).lower() == "true" and not dry
    key = os.environ.get(params.get("api_key_env", "OPENROUTER_API_KEY"), "")
    if send and not key and "transport" not in params:
        raise RuntimeError(
            "OPENROUTER_API_KEY not set (run under infisical-kn-personal-dev)"
        )

    def opt(name: str, cast):
        v = params.get(name)
        return None if v in (None, "") else cast(v)

    p = {
        "bank": params["bank"],
        "transport": params.get("transport") or _urllib_transport,
        "key": key,
        "model": params.get("model", "google/gemini-decision-1"),
        "escalate_to": opt("escalate_to", str),
        "noul_low": float(params.get("noul_low", 0.3)),
        "noul_high": float(params.get("noul_high", 0.7)),
        "conf_below": float(params.get("conf_below", 0.5)),
        "cap": opt("cap", int),
        "cap_usd": opt("cap_usd", float),
        "cache_dir": opt("cache_dir", str),
        "force": bool(params.get("force")),
        "dry_run": dry,
        "max_mb": float(params.get("max_mb", 12)),
        "url": params.get("base_url", "https://openrouter.ai/api/alpha/decisions"),
        "timeout": float(params.get("timeout", 120)),
        "video_timeout": float(params.get("video_timeout", 300)),
        "retries": int(params.get("retries", 4)),
        "subject": params.get("subject", "the subject"),
        "domain": params.get("domain"),
        "tps": float(params.get("tokens_per_second", TOKENS_PER_SECOND)),
        "usd_per_token": float(params.get("usd_per_token", USD_PER_TOKEN)),
        "context": int(params.get("context_tokens", 262144)),
    }
    if send and not p["cache_dir"]:
        raise RuntimeError(
            "cache_dir is required: answered items are kept there, so a capped or killed run "
            "resumes without asking again"
        )
    context = f"{bank['context']}\n" if bank["context"] else ""
    p["texts"] = {k: f"{preamble(p, k)}\n{context}{LABEL[k]}" for k in OPENERS}
    questions = _payload(bank["questions"])
    media = {
        "image": "data:image/jpeg;base64,",
        "clip": "data:video/mp4;base64,",
        "video": "",
    }
    p["fixed"] = {
        k: len(json.dumps(_body(p["model"], p["texts"][k], {"url": media[k]}, questions)))
        for k in OPENERS
    }  # fmt: skip
    p["fixed_tokens"] = p["fixed"]["clip"] // 4
    origins = load_origins(params.get("origins"))
    if not send:
        _dry_run(recs, bank, p, origins)
        raise DryRun
    run = _Run(p)
    with ThreadPoolExecutor(
        max_workers=max(1, int(params.get("concurrency", 4)))
    ) as ex:
        out = list(ex.map(lambda s: _item(s, bank, p, run, origins), recs))
    _report(out, run, p)
    if run.sent and not run.ok:
        raise RuntimeError(
            f"all {run.sent} requests failed; the first: {run.first_error}"
        )
    return out
