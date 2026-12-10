"""The second pass of the funnel (ADR 0009): frames inside the picked clips, each judged, the best frame per clip.

Runs two ordinary stages in `work/` (so each is resumable and runnable alone) and then the core selection:
frames/clip_frames (Clip -> Screen, one frame per `every` seconds inside each picked clip) and
moments/decide_moments (Screen -> Moment, the same bank as the clip pass). Providers are reached by name through the
registry, never imported. Nothing is sent unless `params` carries send=true.
"""

from __future__ import annotations

from pathlib import Path

from teardown_kit import moments, runner
from teardown_kit.contracts import Clip, Moment

FRAMES = ("frames", "clip_frames")
DECIDE = ("moments", "decide_moments")


def refine(
    picks: list[dict],
    work: Path,
    params: dict,
    *,
    every: float = 1.0,
    rank: tuple[str, ...] = ("legible", "live_ui"),
) -> list[dict] | None:
    """Frames at one per `every` seconds inside each picked clip, judged with `params` (decide_moments: bank,
    cache_dir, send, ...), then moments.best_frames. None when the judging pass only printed its plan."""
    if not picks:
        return []
    whole = [r["id"] for r in picks if r["kind"] != "video_clip"]
    if whole:
        raise ValueError(
            f"frames need clips cut to a local mp4; {len(whole)} picks are not (a whole video has no local file)"
        )
    clips = [
        Clip(
            id=r["id"],
            url=r["source_video"],
            start_s=r["start_s"],
            end_s=r["end_s"],
            file=r["file"],
            origin=r["origin"],
            source_file=r["source_file"],
        )
        for r in picks
    ]
    (work / "clips").mkdir(parents=True, exist_ok=True)
    (work / "clips" / "all.jsonl").write_text(
        "".join(c.model_dump_json() + "\n" for c in clips)
    )
    for (stage, provider), src, dst, p in (
        (FRAMES, "clips", "frames", {"out_dir": str(work / "img"), "every": every}),
        (DECIDE, "frames", "moments", params),
    ):
        ms = runner.run_stage(stage, provider, work / src, work / dst, params=p)
        if bad := [m.error for m in ms if m.status == "failed"]:
            raise RuntimeError(f"{stage}/{provider} failed: {bad[0]}")
    if all(m.status == "skipped" and m.n_out == 0 for m in ms):
        return None  # a plan only: no send=true
    frames = runner.read_records(work / "moments", Moment)
    have = {q for f in frames for q in f.answers}
    if have and (missing := [q for q in rank if q not in have]):
        raise ValueError(
            f"no judged frame answered {missing}; the bank answered {sorted(have)} (see --rank)"
        )
    return moments.best_frames(picks, frames, rank)  # type: ignore[arg-type]
