"""Per-stage usage metering: calls, tokens, cost and seconds, recorded by providers, written by the runner.

A provider calls `record(...)` (or `record_claude(...)` with the headless Claude CLI's JSON envelope) once per external call.
`runner.run_stage` resets the meter, runs the stage, then appends one entry to `<out_dir>/usage.json`. Meter keys are
(provider, model), so a stage that mixes models (opus cross-check, sonnet bulk) stays separable. `summarize` and the
`teardown-kit usage` command add the entries up across stage directories.

cost_usd is whatever the provider reports. For the Claude CLI that is `total_cost_usd`, the API-equivalent price of the
tokens: on a subscription it is not billed, it tells you what the same work would cost on the API. Providers without
a reported cost leave it None (and the summary shows it as unknown, never 0).
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path

FIELDS = (
    "calls",
    "failed",
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "seconds",
)
_lock = threading.Lock()
_meter: dict[tuple[str, str], dict] = {}


def _blank() -> dict:
    return {**dict.fromkeys(FIELDS, 0), "seconds": 0.0, "cost_usd": None}


def reset() -> None:
    with _lock:
        _meter.clear()


def record(
    provider: str,
    model: str = "",
    *,
    calls: int = 1,
    failed: int = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
    cost_usd: float | None = None,
    seconds: float = 0.0,
) -> None:
    """Add one external call's usage to the current meter. Safe to call from worker threads."""
    with _lock:
        m = _meter.setdefault((provider, model), _blank())
        m["calls"] += calls
        m["failed"] += failed
        m["input_tokens"] += input_tokens
        m["output_tokens"] += output_tokens
        m["cache_read_tokens"] += cache_read_tokens
        m["cache_write_tokens"] += cache_write_tokens
        m["seconds"] += seconds
        if cost_usd is not None:
            m["cost_usd"] = (m["cost_usd"] or 0.0) + cost_usd


def record_claude(
    provider: str, model: str, env: dict, *, failed: bool = False
) -> None:
    """Record one `claude -p --output-format json` envelope (keys: usage, total_cost_usd, duration_ms, is_error)."""
    u = env.get("usage") or {}
    cost = env.get("total_cost_usd")
    record(
        provider,
        model,
        failed=int(failed or bool(env.get("is_error"))),
        input_tokens=int(u.get("input_tokens") or 0),
        output_tokens=int(u.get("output_tokens") or 0),
        cache_read_tokens=int(u.get("cache_read_input_tokens") or 0),
        cache_write_tokens=int(u.get("cache_creation_input_tokens") or 0),
        cost_usd=float(cost) if isinstance(cost, (int, float)) else None,
        seconds=float(env.get("duration_ms") or 0) / 1000,
    )


def drain() -> dict[str, dict]:
    """Take the meter's totals, keyed 'provider|model', and clear it."""
    with _lock:
        out = {f"{p}|{m}": dict(v) for (p, m), v in _meter.items()}
        _meter.clear()
    return out


def append_run(
    out_dir: Path,
    stage: str,
    provider: str,
    wall_seconds: float,
    totals: dict[str, dict],
) -> None:
    """Append one run's totals to out_dir/usage.json (a list; one entry per run_stage call that made any call)."""
    f = Path(out_dir) / "usage.json"
    runs = json.loads(f.read_text()) if f.exists() else []
    runs.append(
        {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "stage": stage,
            "provider": provider,
            "wall_seconds": round(wall_seconds, 1),
            "totals": totals,
        }
    )
    f.write_text(json.dumps(runs, indent=2))


def find(paths: list[Path]) -> list[Path]:
    """usage.json files: the paths themselves, or <dir>/usage.json, or <dir>/*/usage.json."""
    out: list[Path] = []
    for p in map(Path, paths):
        if p.is_file():
            out.append(p)
        else:
            out += [
                f
                for f in [p / "usage.json", *sorted(p.glob("*/usage.json"))]
                if f.exists()
            ]
    return out


def summarize(files: list[Path]) -> list[dict]:
    """One row per (stage, provider, model), summed over every run in the files; cost None if no run reported one."""
    rows: dict[tuple[str, str, str], dict] = {}
    for f in files:
        for run in json.loads(f.read_text()):
            for key, t in run["totals"].items():
                prov, _, model = key.partition("|")
                r = rows.setdefault(
                    (run["stage"], prov, model),
                    {**_blank(), "runs": 0, "wall_seconds": 0.0},
                )
                r["runs"] += 1
                r["wall_seconds"] += run.get("wall_seconds", 0.0)
                for k in FIELDS:
                    r[k] += t.get(k, 0)
                if t.get("cost_usd") is not None:
                    r["cost_usd"] = (r["cost_usd"] or 0.0) + t["cost_usd"]
    return [
        {"stage": s, "provider": p, "model": m, **v}
        for (s, p, m), v in sorted(rows.items())
    ]


def format_table(rows: list[dict]) -> str:
    head = (
        "stage",
        "provider",
        "model",
        "calls",
        "failed",
        "in_tok",
        "out_tok",
        "cache_r",
        "cache_w",
        "cost_usd",
        "secs",
    )
    lines: list[tuple[str, ...]] = [head]
    for r in rows:
        lines.append(
            (
                r["stage"],
                r["provider"],
                r["model"] or "-",
                str(r["calls"]),
                str(r["failed"]),
                f"{r['input_tokens']:,}",
                f"{r['output_tokens']:,}",
                f"{r['cache_read_tokens']:,}",
                f"{r['cache_write_tokens']:,}",
                "?" if r["cost_usd"] is None else f"{r['cost_usd']:.2f}",
                f"{r['seconds']:.0f}",
            )
        )
    known = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    lines.append(
        (
            "TOTAL",
            "",
            "",
            str(sum(r["calls"] for r in rows)),
            str(sum(r["failed"] for r in rows)),
            f"{sum(r['input_tokens'] for r in rows):,}",
            f"{sum(r['output_tokens'] for r in rows):,}",
            f"{sum(r['cache_read_tokens'] for r in rows):,}",
            f"{sum(r['cache_write_tokens'] for r in rows):,}",
            (f"{sum(known):.2f}" + ("+" if len(known) < len(rows) else ""))
            if known
            else "?",
            f"{sum(r['seconds'] for r in rows):.0f}",
        )
    )
    w = [max(len(line[i]) for line in lines) for i in range(len(head))]
    return "\n".join(
        "  ".join(c.ljust(w[i]) if i < 3 else c.rjust(w[i]) for i, c in enumerate(line))
        for line in lines
    )
