"""Video frame provider: frames (SourceDoc video -> Screen). Leaf: registers on import.

Downloads a low-res copy with yt-dlp (run as bin="uvx yt-dlp --js-runtimes node" when not installed), then ffmpeg keeps
frame 0 plus scene-change frames (scene > `scene`, at least `min_gap` s apart), at most `max_frames` per video (evenly
thinned). A failed download (YouTube 429) is a gap record with file="", never an absence (ADR 0005).
"""

from __future__ import annotations

import shlex
import tempfile
import time
from pathlib import Path

from teardown_kit.contracts import Screen, SourceDoc
from teardown_kit.providers._screen_media import (
    dims,
    download,
    media_stem,
    pick_frames,
    sha,
)
from teardown_kit.registry import register

_sleep = time.sleep  # patched in tests


def _thin(items: list, n: int) -> list:
    if len(items) <= n:
        return items
    return (
        [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]
        if n > 1
        else items[:1]
    )


@register("frames", "video_frames", inp=SourceDoc, out=Screen, version="1")
def video_frames(recs: list[SourceDoc], params: dict) -> list[Screen]:
    """SourceDoc (video) -> Screens. Required: out_dir. Optional: bin (yt-dlp), format, scene (0.3), min_gap (3),
    max_frames (25), vendor_only (true: third-party videos are skipped), timeout (900), pause (seconds between
    downloads, 0), ffmpeg (binary), keep_video (dir to keep the downloaded files in), every (seconds: one frame every
    N seconds instead of scene changes, or `auto` = 6; max_frames then has no default), height (max frame height in px: taller
    frames are scaled down, others kept; default the video's own, so set `format` too for more than the 480p source)."""
    binary = shlex.split(params.get("bin", "yt-dlp"))
    fmt = params.get("format", "wv*[height>=480]/wv*")
    scene, gap_s = float(params.get("scene", 0.3)), float(params.get("min_gap", 3))
    raw = str(params.get("every", "")).lower()
    # every=auto: one frame every 6 s. Scene changes are too sparse on UI screen recordings (5-6 frames a video), so the
    # template recipe asks for `every` and `auto` is the obvious default for a caller who does not.
    every = 6.0 if raw == "auto" else (float(raw) if raw else None)
    cap = (
        int(params["max_frames"]) if "max_frames" in params else (None if every else 25)
    )
    scale = (
        f",scale=-2:min(ih\\,{int(params['height'])})" if params.get("height") else ""
    )
    timeout, ff = int(params.get("timeout", 900)), params.get("ffmpeg", "ffmpeg")
    vendor_only = str(params.get("vendor_only", "true")).lower() != "false"
    out = Path(params["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    screens: list[Screen] = []
    for i, d in enumerate(r for r in recs if r.origin == "vendor" or not vendor_only):
        if i and params.get("pause"):
            _sleep(float(params["pause"]))
        vid = media_stem(d.url)
        with tempfile.TemporaryDirectory() as td:
            file, err = download(binary, fmt, d.url, td, timeout)
            if file is None:
                (out / f"{vid}.block.txt").write_text(
                    f"url: {d.url}\ngap: blocked\nerror: {err}\n"
                )
                screens.append(
                    Screen(
                        id=sha(d.url.encode())[:12],
                        url=d.url,
                        file="",
                        kind="video_frame",
                        sha256="",
                        source_video=d.url,
                        gap="blocked",
                    )
                )
                continue
            if params.get("keep_video"):
                keep = Path(params["keep_video"])
                keep.mkdir(parents=True, exist_ok=True)
                (keep / f"{vid}{file.suffix}").write_bytes(file.read_bytes())
            cond = (
                f"eq(n\\,0)+gte(t-prev_selected_t\\,{every:g})"
                if every
                else f"eq(n\\,0)+gt(scene\\,{scene})*gte(t-prev_selected_t\\,{gap_s})"
            )
            got = pick_frames(file, td, cond, scale, ff)
            for p, t in got if cap is None else _thin(got, cap):
                data = p.read_bytes()
                dest = out / f"{vid}-{int(t * 10):06d}.jpg"
                dest.write_bytes(data)
                w, h = dims(dest) or (None, None)
                screens.append(
                    Screen(
                        id=sha(f"{vid}|{t}".encode())[:12], url=f"{d.url}&t={int(t)}s", file=str(dest), kind="video_frame",
                        sha256=sha(data), source_video=d.url, t_seconds=round(t, 2), variant="frame", width=w, height=h,
                    )
                )  # fmt: skip
    return screens
