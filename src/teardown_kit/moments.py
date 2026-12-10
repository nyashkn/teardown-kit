"""Pick the best Moments per value of a bank question, and the best frame inside a picked clip (ADR 0009).

Core: reads Moment records, never providers. A clip's answers are per clip, so a clip pick carries the clip's bounds,
not a moment inside it; frame times come only from the second pass (`best_frames` over judged frames).
"""

from __future__ import annotations

from math import prod

from teardown_kit.contracts import Moment

TIME = {
    "web_page": "page image",
    "video_frame": "frame time",
    "video_clip": "clip bounds: the answers are per clip, not per moment; frame times come from the second pass (--frames)",
    "video_whole": "whole video: the answers are per video and carry no time",
}


def span(m: Moment) -> tuple[float, float] | None:
    """Where the moment sits in its video: a frame is a point, a clip its bounds, a whole video 0 to its end."""
    if m.t_seconds is not None:
        return m.t_seconds, m.t_seconds
    if m.start_s is not None:
        return m.start_s, m.end_s if m.end_s is not None else m.start_s
    return None


def link(m: Moment) -> str:
    """Deep link: <video url>&t=<n>s at the frame or at the start of a clip; the page url for a page image."""
    s = span(m)
    return f"{m.source_video}&t={int(s[0])}s" if m.source_video and s else m.url


def _apart(a: Moment, b: Moment, min_gap: float) -> bool:
    """False when both are in one video and less than min_gap seconds apart (overlapping spans are 0 apart)."""
    sa, sb = span(a), span(b)
    if not (a.source_video and a.source_video == b.source_video and sa and sb):
        return True
    return max(0.0, max(sa[0], sb[0]) - min(sa[1], sb[1])) >= min_gap


def _at_least(m: Moment, question: str, floor: float) -> bool:
    a = m.answers.get(question)
    return a is not None and isinstance(a.value, (int, float)) and a.value >= floor


def _answers(m: Moment) -> dict:
    return {q: a.model_dump() for q, a in m.answers.items()}


def pick(
    moments: list[Moment],
    by: str,
    *,
    top: int = 3,
    min_gap: float = 20.0,
    per_origin: int | None = None,
    minimums: dict[str, float] | None = None,
) -> list[dict]:
    """For each value of the choice question `by`, the `top` Moments with the highest confidence in that answer.

    Within one value: picks from the same video are at least `min_gap` seconds apart (clips that overlap are 0 apart);
    with `per_origin`, no origin supplies more than that many picks (set it below `top` so both vendor and third-party
    can appear). `minimums` drops Moments whose numeric answer (a noul probability or score) for a question is below
    the given value, or missing. Ties break by Moment id, so the result is deterministic. Gap records and Moments
    without a `by` answer are skipped. A clip row has start_s and end_s, and says its time is the clip's bounds.
    """
    groups: dict[str, list[Moment]] = {}
    for m in moments:
        a = m.answers.get(by)
        if m.gap or a is None or not isinstance(a.value, str):
            continue
        if not all(_at_least(m, q, t) for q, t in (minimums or {}).items()):
            continue
        groups.setdefault(a.value, []).append(m)
    rows: list[dict] = []
    for value, ms in sorted(groups.items()):
        ms.sort(key=lambda m: (-(m.answers[by].confidence or 0.0), m.id))
        taken: list[Moment] = []
        for m in ms:
            if len(taken) == top:
                break
            if per_origin is not None and (
                sum(t.origin == m.origin for t in taken) >= per_origin
            ):
                continue
            if not all(_apart(m, t, min_gap) for t in taken):
                continue
            taken.append(m)
        rows += [
            {
                "by": by,
                "value": value,
                "rank": rank,
                "id": m.id,
                "kind": m.kind,
                "file": m.file,
                "source_video": m.source_video,
                "t_seconds": m.t_seconds,
                "start_s": m.start_s,
                "end_s": m.end_s,
                "source_file": m.source_file,
                "link": link(m),
                "time": TIME[m.kind],
                "origin": m.origin,
                "confidence": m.answers[by].confidence,
                "answers": _answers(m),
                "flags": m.flags,
            }
            for rank, m in enumerate(taken, 1)
        ]
    return rows


def best_frames(
    picks: list[dict],
    frames: list[Moment],
    rank: tuple[str, ...] = ("legible", "live_ui"),
) -> list[dict]:
    """For each picked clip, the one judged frame inside its bounds with the highest product of the `rank` answers (noul
    probabilities such as legible and live_ui); ties by the mean confidence of those answers, then by frame id. A clip
    with no usable frame stays in the output with its frame fields empty, so the gap shows. The frame's time and link
    come from the frame; the clip's bounds stay in clip_start_s and clip_end_s. A frame whose own answer to the pick's
    question differs from the clip's (a title card in a student-chat clip) is kept and flagged differs:<question>=<value>."""
    out: list[dict] = []
    for r in picks:
        lo, hi = r["start_s"], r["end_s"] if r["end_s"] is not None else float("inf")
        best: tuple[float, float, str, Moment] | None = None
        for f in frames:
            if (
                f.gap
                or f.source_video != r["source_video"]
                or f.t_seconds is None
                or not lo <= f.t_seconds <= hi
            ):
                continue
            a = [
                x
                for q in rank
                if (x := f.answers.get(q)) and isinstance(x.value, (int, float))
            ]
            if len(a) < len(rank):
                continue  # a ranking answer is missing, or is not a probability
            key = (
                -prod(float(x.value) for x in a),
                -sum(x.confidence or 0.0 for x in a) / len(a),
                f.id,
            )
            if best is None or key < best[:3]:
                best = (*key, f)
        f = best[3] if best else None
        own = (
            f.answers.get(r["by"]) if f else None
        )  # the frame's own answer to the question the clip was picked by
        differs = (
            [f"differs:{r['by']}={own.value}"]
            if own and own.value != r["value"]
            else []
        )
        out.append(
            {
                "by": r["by"],
                "value": r["value"],
                "rank": r["rank"],
                "origin": r["origin"],
                "source_video": r["source_video"],
                "clip_id": r["id"],
                "clip_start_s": r["start_s"],
                "clip_end_s": r["end_s"],
                "clip_file": r["file"],
                "clip_confidence": r["confidence"],
                "clip_answers": r["answers"],
                "id": f.id if f else None,
                "file": f.file if f else None,
                "t_seconds": f.t_seconds if f else None,
                "link": link(f) if f else r["link"],
                "score": -best[0] if best else None,
                "answers": _answers(f) if f else None,
                "flags": [*f.flags, *differs] if f else ["no_frame"],
                "time": (
                    "frame time, from the second pass; the clip bounds are clip_start_s to clip_end_s"
                    if f
                    else "no judged frame in the clip: the link is the clip start"
                ),
            }
        )
    return out
