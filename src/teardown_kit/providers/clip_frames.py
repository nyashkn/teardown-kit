"""Frames inside clips: frames (Clip -> Screen). Leaf: registers on import. ADR 0009.

The second pass of the funnel: one frame every `every` seconds (1) inside each clip, from the full download when the clip
kept one (Clip.source_file, the original quality) and otherwise from the clip's own mp4. Frame times are in the whole
video: the clip's start plus the offset, so `t_seconds` and the deep link `<video url>&t=<n>s` point at the frame, not at
the clip. A clip with no local video yields a gap record, never an absence (ADR 0005). Frames shared by overlapping clips
are kept once.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from teardown_kit.contracts import Clip, Screen
from teardown_kit.providers._screen_media import dims, media_stem, pick_frames, sha
from teardown_kit.registry import register


def _gap(c: Clip) -> Screen:
    return Screen(
        id=sha(f"{c.url}|{c.start_s:g}|{c.end_s}".encode())[:12],
        url=c.url,
        file="",
        kind="video_frame",
        sha256="",
        source_video=c.url,
        gap="blocked",
    )


@register("frames", "clip_frames", inp=Clip, out=Screen, version="1")
def clip_frames(recs: list[Clip], params: dict) -> list[Screen]:
    """Clip -> Screens. Required: out_dir. Optional: every (1: seconds between frames), height (max frame height in px),
    ffmpeg (binary)."""
    every, ff = float(params.get("every", 1)), params.get("ffmpeg", "ffmpeg")
    scale = (
        f",scale=-2:min(ih\\,{int(params['height'])})" if params.get("height") else ""
    )
    out = Path(params["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    cond = f"eq(n\\,0)+gte(t-prev_selected_t\\,{every:g})"
    screens: dict[str, Screen] = {}
    for c in recs:
        source = (
            c.source_file if c.source_file and Path(c.source_file).exists() else None
        )
        src = source or (c.file if c.file and Path(c.file).exists() else None)
        if c.gap or src is None:
            screens.setdefault(_gap(c).id, _gap(c))
            continue
        length = None if c.end_s is None else c.end_s - c.start_s
        # the full download is read from the clip's start; the clip's own mp4 already begins there
        window = (c.start_s, length) if source and length else None
        vid = media_stem(c.url)
        with tempfile.TemporaryDirectory() as td:
            for p, offset in pick_frames(src, td, cond, scale, ff, window):
                t = round(c.start_s + offset, 3)
                if c.end_s is not None and t > c.end_s:
                    continue
                sid = sha(f"{vid}|{t}".encode())[:12]
                if sid in screens:
                    continue  # the overlap of two clips
                data = p.read_bytes()
                dest = out / f"{vid}-{int(t * 10):06d}.jpg"
                dest.write_bytes(data)
                w, h = dims(dest) or (None, None)
                screens[sid] = Screen(
                    id=sid, url=f"{c.url}&t={int(t)}s", file=str(dest), kind="video_frame",
                    sha256=sha(data), source_video=c.url, t_seconds=t, variant="frame", width=w, height=h,
                )  # fmt: skip
    return list(screens.values())
