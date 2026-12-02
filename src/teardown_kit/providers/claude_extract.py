"""Claude Code CLI extractor: SourceDoc -> Claim, one shard per doc (ADR 0005, label-free open coding).

Runs `claude -p` headless on the signed-in subscription (no API key). A doc is chunked by headings, each
chunk is extracted separately, results are merged. Every claim must quote the doc verbatim: ungrounded ones
are dropped (checks.ungrounded) and, if params['dropped_dir'] is set, written there for inspection.
Params: bin, model, timeout, retries, chunk_chars, chunk_workers, subject, segments, dropped_dir.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import yaml
from pydantic import ValidationError

from teardown_kit import usage
from teardown_kit.checks import ungrounded
from teardown_kit.contracts import Claim, DataInput, SourceDoc
from teardown_kit.registry import register

PROMPT = (Path(__file__).parent.parent / "prompts" / "extract.md").read_text()
SYSTEM = "You are a precise evidence extractor. Output JSON only."
HEADING = re.compile(r"^#{1,6}\s", re.MULTILINE)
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

_sleep = time.sleep  # patched in tests


def chunk(text: str, limit: int) -> list[str]:
    """Split at headings into pieces <= limit chars (oversize sections split at blank lines, then hard).
    Pieces concatenate back to the exact text, so quotes never straddle a lost boundary except at a cut."""
    starts = [m.start() for m in HEADING.finditer(text)]
    sections = [
        text[a:b]
        for a, b in zip([0, *starts], [*starts, len(text)], strict=True)
        if a != b
    ]
    parts: list[str] = []
    for s in sections:
        while len(s) > limit:
            cut = s.rfind("\n\n", 0, limit)
            cut = (
                cut + 2 if cut > limit // 2 else limit
            )  # shortcut: hard cut mid-paragraph, only for walls of text
            parts.append(s[:cut])
            s = s[cut:]
        parts.append(s)
    out: list[str] = []
    for p in parts:  # pack neighbours up to the limit
        if out and len(out[-1]) + len(p) <= limit:
            out[-1] += p
        else:
            out.append(p)
    return [c for c in out if c.strip()]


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
            usage.record("claude_extract", model, failed=1, seconds=timeout)
            continue
        try:
            env = json.loads(r.stdout)
        except ValueError:
            err = f"exit {r.returncode}, not JSON: {(r.stderr or r.stdout)[:300]}"
            usage.record("claude_extract", model, failed=1)
            continue
        usage.record_claude("claude_extract", model, env, failed=bool(r.returncode))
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


def _items(raw: str) -> list:
    data = _find_json(raw)
    if isinstance(data, dict):
        data = data.get("claims", [])
    return data if isinstance(data, list) else []


def _claim(it, doc: SourceDoc, subject: str, segments: set[str]) -> Claim | None:
    """Build a Claim (id filled later) from one model item; None when malformed."""
    if not isinstance(it, dict):
        return None
    code, quote = (
        str(it.get("open_code") or "").strip(),
        str(it.get("quote") or "").strip(),
    )
    if not code or not quote:
        return None
    ins = []
    for d in it.get("data_inputs") or []:
        if isinstance(d, dict) and d.get("name"):
            try:
                ins.append(
                    DataInput(
                        **{
                            **d,
                            "origin": d.get("origin")
                            if d.get("origin") in ORIGINS
                            else "unknown",
                        }
                    )
                )
            except ValidationError:
                continue
    seg = it.get("segment")
    outs = it.get("client_outputs") or []
    return Claim(
        id="",
        subject=subject,
        open_code=code,
        quote=quote,
        source_url=doc.url,
        source_file=doc.file,
        segment=seg
        if isinstance(seg, str) and (not segments or seg in segments)
        else doc.segment,
        grade="C"
        if it.get("grade") == "C"
        else "B",  # vendor self-description is never A
        data_inputs=ins,
        client_outputs=[str(o) for o in outs if isinstance(o, str) and o.strip()],
    )


def _context(params: dict, doc: SourceDoc) -> tuple[str, list[str]]:
    subj_file = Path(params.get("subject_file", "subject.yml"))
    meta = yaml.safe_load(subj_file.read_text()) if subj_file.exists() else {}
    segs = params.get("segments")
    segs = segs.split(",") if isinstance(segs, str) else (meta.get("segments") or [])
    return params.get("subject") or meta.get("subject") or urlparse(
        doc.url
    ).netloc, segs


@register("extract", "claude_extract", inp=SourceDoc, out=Claim, version="1")
def claude_extract(recs: list[SourceDoc], params: dict) -> list[Claim]:
    """SourceDoc -> Claim (shard by id). Gap docs (no file) yield no claims."""
    binary, model = params.get("bin", "claude"), params.get("model", "sonnet")
    timeout, retries = int(params.get("timeout", 600)), int(params.get("retries", 3))
    limit, workers = (
        int(params.get("chunk_chars", 12000)),
        int(params.get("chunk_workers", 1)),
    )
    out: list[Claim] = []
    for doc in recs:
        if doc.gap or not doc.file:
            continue
        text = Path(doc.file).read_text(errors="replace")
        subject, segs = _context(params, doc)
        head = (
            PROMPT.replace("<<SUBJECT>>", subject)
            .replace("<<URL>>", doc.url)
            .replace("<<ORIGIN>>", doc.origin)
            .replace("<<SEGMENTS>>", ", ".join(segs) or "unspecified")
        )

        def run(c: str, head=head) -> str:
            return _call(
                binary, model, f"{head}\n\n<passage>\n{c}\n</passage>", timeout, retries
            )

        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            replies = list(ex.map(run, chunk(text, limit)))
        found = [
            c
            for r in replies
            for it in _items(r)
            if (c := _claim(it, doc, subject, set(segs)))
        ]
        bad = {id(c) for c in ungrounded(found, {doc.file: text})}
        if bad and params.get("dropped_dir"):
            d = Path(params["dropped_dir"])
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{doc.id}.dropped.json").write_text(
                json.dumps([c.model_dump() for c in found if id(c) in bad], indent=1)
            )
        out += [
            c.model_copy(update={"id": f"{doc.id}-{n:02d}"})
            for n, c in enumerate((c for c in found if id(c) not in bad), 1)
        ]
    return out
