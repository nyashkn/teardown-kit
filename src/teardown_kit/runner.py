"""Run one stage over shards, concurrently, resumably (ADR 0002, 0004)."""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel

from teardown_kit import decisions, usage
from teardown_kit.contracts import Decision, Manifest
from teardown_kit.registry import DryRun, Provider, get


def _sha(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode()
    ).hexdigest()


def read_records[T: BaseModel](directory: Path, model: type[T]) -> list[T]:
    out: list[T] = []
    for f in sorted(Path(directory).glob("*.jsonl")):
        for line in f.read_text().splitlines():
            if line.strip():
                out.append(model.model_validate_json(line))
    return out


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:120] or "_"


def _run_shard(
    p: Provider,
    shard: str,
    recs: list[BaseModel],
    out_dir: Path,
    params: dict,
    force: bool,
) -> Manifest:
    in_sha = _sha([r.model_dump() for r in recs])
    base = Manifest(
        stage=p.stage,
        provider=f"{p.name}@{p.version}",
        shard=shard,
        params_sha=_sha(params),
        input_sha=in_sha,
        n_in=len(recs),
    )
    data, mf = (
        out_dir / f"{_safe(shard)}.jsonl",
        out_dir / f"{_safe(shard)}.manifest.json",
    )
    if not force and data.exists() and mf.exists():
        prev = Manifest.model_validate_json(mf.read_text())
        if prev.status == "ok" and (prev.provider, prev.params_sha, prev.input_sha) == (
            base.provider,
            base.params_sha,
            base.input_sha,
        ):
            return prev.model_copy(update={"status": "skipped"})
    try:
        out = p.fn(
            recs, {**params, "force": True} if force else params
        )  # after hashing: force is not a param of the run
        for o in out:
            if not isinstance(o, p.out):
                raise TypeError(
                    f"provider returned {type(o).__name__}, contract says {p.out.__name__}"
                )
        data.write_text("".join(o.model_dump_json() + "\n" for o in out))
        done = base.model_copy(update={"n_out": len(out), "status": "ok"})
    except DryRun:
        # the provider only printed its plan: no data, no manifest, nothing deleted
        return base.model_copy(update={"status": "skipped"})
    except Exception as e:  # noqa: BLE001 - one bad shard must not stop the others
        data.unlink(missing_ok=True)
        done = base.model_copy(
            update={"status": "failed", "error": f"{type(e).__name__}: {e}"}
        )
    mf.write_text(done.model_dump_json(indent=2))
    return done


def run_stage(
    stage: str,
    provider: str,
    in_dir: Path,
    out_dir: Path,
    *,
    shard_by: str | None = None,
    workers: int = 4,
    params: dict | None = None,
    force: bool = False,
) -> list[Manifest]:
    p = get(stage, provider)
    params = params or {}
    recs = read_records(in_dir, p.inp)
    groups: dict[str, list[BaseModel]] = defaultdict(list)
    for r in recs:
        groups[str(getattr(r, shard_by)) if shard_by else "all"].append(r)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    usage.reset()
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [
            ex.submit(_run_shard, p, s, rs, out_dir, params, force)
            for s, rs in sorted(groups.items())
        ]
        done = [f.result() for f in futs]
    if (
        totals := usage.drain()
    ):  # skipped shards make no calls, so a pure resume adds nothing
        usage.append_run(
            out_dir, stage, f"{p.name}@{p.version}", time.monotonic() - t0, totals
        )
    return done


def verify(directory: Path, model: type[BaseModel]) -> int:
    """Count records that validate; raises pydantic.ValidationError on the first bad one."""
    if (
        model is Decision
    ):  # `site decisions` writes a legacy row layout; load normalises it
        return len(decisions.load(directory)) if Path(directory).exists() else 0
    return len(read_records(directory, model))
