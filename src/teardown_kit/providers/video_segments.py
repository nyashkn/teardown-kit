"""Video segment provider: segment (SourceDoc or Seed video -> Clip). Leaf: registers on import. ADR 0009.

A video becomes clips of `seg` seconds (30) that overlap by `overlap` (5). yt-dlp downloads it once (run as
bin="uvx yt-dlp --js-runtimes node" when not installed); ffmpeg cuts each span into a small re-encoded mp4: no audio
unless audio=true, height at most `height` (720), crf 28, frame rate `fps` (8). A clip that would make a request over
`max_mb` (12; base64 adds a third) is re-cut at lower height and frame rate until it fits. `whole=true` makes one Clip per
video and downloads nothing: it is sent by its public url, for the cheap video-level pass. `keep_video` keeps the full
download (Clip.source_file), so frames can later be taken from the original. A failed download is a gap record, never an
absence (ADR 0005). Like frames, third-party videos are skipped unless vendor_only=false.

dry_run=true downloads, cuts and sends nothing: it counts the requests and estimates the cost of a whole-video pass and
of the segments, from video lengths (`durations`: a JSON file {url: seconds}, else yt-dlp metadata, no download).
"""

from __future__ import annotations

import json
import shlex
import shutil
import tempfile
import time
from collections import Counter
from pathlib import Path

from teardown_kit.contracts import Clip, Seed, SourceDoc
from teardown_kit.providers._screen_media import (
    dims,
    download,
    ffmpeg,
    file_seconds,
    media_stem,
    sha,
    url_seconds,
)
from teardown_kit.providers.decide_moments import fixed_tokens
from teardown_kit.registry import DryRun, register

_sleep = time.sleep  # patched in tests
FIT = (
    (1.0, 1.0),
    (1.0, 0.6),
    (0.75, 0.5),
    (0.5, 0.4),
    (0.35, 0.3),
)  # (height, frame rate) as a share of the asked-for values, tried in turn until the clip fits


def plan_segments(
    duration: float, seg: float = 30, overlap: float = 5
) -> list[tuple[float, float]]:
    """(start, end) spans that cover `duration`: `seg` long, each starting `overlap` before the one before ends. The last
    span stops at the end of the video, and none is made that would only repeat the overlap."""
    if not 0 <= overlap < seg:
        raise ValueError(
            f"seg {seg} must be longer than overlap {overlap} (and overlap not negative)"
        )
    spans: list[tuple[float, float]] = []
    start = 0.0
    while duration > 0 and (not spans or start + overlap < duration):
        spans.append((start, min(start + seg, duration)))
        start = round(start + seg - overlap, 3)
    return spans


def file_limit(max_mb: float) -> int:
    """Largest mp4 whose base64 request body stays under max_mb (with room for the question text)."""
    return int(max_mb * 1024 * 1024 * 3 / 4) - 10_000


def cut(
    src: Path,
    start: float,
    length: float,
    dest: Path,
    p: dict,
    ffmpeg_bin: str = "ffmpeg",
) -> bool:
    """Cut a span of src into dest, shrinking height and frame rate until it is under the size limit. The smallest try
    is kept if none fits (decide_moments then flags the clip too_big). False when ffmpeg made no file."""
    for hf, rf in FIT:
        h = max(144, int(p["height"] * hf) // 2 * 2)
        f = max(1.0, round(p["fps"] * rf, 1))
        audio = ["-c:a", "aac", "-b:a", "48k"] if p["audio"] else ["-an"]
        r = ffmpeg(
            ["-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(src),
             "-vf", f"scale=-2:min(ih\\,{h}),fps={f:g}",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", str(p["crf"]), "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", *audio, str(dest)],
            ffmpeg_bin,
        )  # fmt: skip
        if r.returncode or not dest.exists():
            return False
        if dest.stat().st_size <= p["max_bytes"]:
            break
    return True


def _plan(rows: list[tuple[str, str | None, float | None]], p: dict) -> None:
    """Print the request count and estimated cost of a whole-video pass and of the segments."""
    known = [(u, s) for u, _, s in rows if s]
    spans = [plan_segments(s, p["seg"], p["overlap"]) for _, s in known]
    n_seg = sum(map(len, spans))
    seg_s = sum(e - b for sp in spans for b, e in sp)
    whole_s = sum(s for _, s in known)
    longest = max((s for _, s in known), default=0.0)

    def est(requests: int, seconds: float) -> str:
        tokens = seconds * p["tps"] + requests * p["text_tokens"]
        return f"~{tokens / 1e6:.2f}M tokens, est ${tokens * p['usd_per_token']:.3f}"

    origins = Counter(o for _, o, _ in rows)
    over = "  OVER THE CONTEXT" if longest * p["tps"] > p["context"] else ""
    print("video_segments DRY RUN: nothing is downloaded, cut or sent")
    print(
        f"videos      {len(rows)} ({', '.join(f'{o} {n}' for o, n in sorted(origins.items()))}); "
        f"{len(known)} with a known length, {len(rows) - len(known)} without (not counted)"
    )
    print(
        f"whole       {len(known)} requests, {whole_s:,.0f} s of video, {est(len(known), whole_s)}"
    )
    print(
        f"segments    {n_seg:,} requests of {p['seg']:g} s with {p['overlap']:g} s overlap, {seg_s:,.0f} s of video "
        f"sent (the overlap twice), {est(n_seg, seg_s)}"
    )
    print(
        f"longest     {longest:,.0f} s = ~{longest * p['tps']:,.0f} tokens as one whole-video request "
        f"(context {p['context']:,}){over}"
    )
    print(
        f"basis       {p['tps']:g} input tokens per second of video, ${p['usd_per_token'] * 1e6:g} per million input tokens "
        f"(measured: 79 s of video = 8,026 tokens = $0.0008), plus {p['text_tokens']:,} tokens of question text per "
        "request"
        + (
            ""
            if p["text_tokens"]
            else " (none counted: pass bank=<file> to include it)"
        )
    )


@register("segment", "video_segments", inp=SourceDoc, out=Clip, version="1")
@register("segment", "video_segments_seeds", inp=Seed, out=Clip, version="1")
def video_segments(recs: list[SourceDoc] | list[Seed], params: dict) -> list[Clip]:
    """Videos -> Clips. Params: out_dir (required to cut), seg (30), overlap (5), height (720), fps (8), crf (28),
    audio (false), max_mb (12), whole (false: one Clip per video, nothing downloaded), keep_video (dir for the full
    downloads), format (yt-dlp format; default the best video up to `height`), bin (yt-dlp), ffmpeg, timeout (900),
    pause (seconds between downloads), vendor_only (true), durations (JSON file {url: seconds}), dry_run (true),
    bank (a question bank: its text is counted in the dry run's cost), tokens_per_second (100), usd_per_token (1e-7),
    context_tokens (262144)."""
    binary = shlex.split(params.get("bin", "yt-dlp"))
    p = {
        "seg": float(params.get("seg", 30)),
        "overlap": float(params.get("overlap", 5)),
        "height": int(params.get("height", 720)),
        "fps": float(params.get("fps", 8)),
        "crf": int(params.get("crf", 28)),
        "audio": str(params.get("audio", "false")).lower() == "true",
        "max_bytes": file_limit(float(params.get("max_mb", 12))),
        "tps": float(params.get("tokens_per_second", 100)),
        "usd_per_token": float(params.get("usd_per_token", 1e-7)),
        "context": int(params.get("context_tokens", 262144)),
        "text_tokens": fixed_tokens(params["bank"]) if params.get("bank") else 0,
    }
    plan_segments(0, p["seg"], p["overlap"])  # a bad seg/overlap fails before any work
    whole = str(params.get("whole", "false")).lower() == "true"
    fmt = params.get("format") or (
        f"bv*[height<={p['height']}]" + ("+ba" if p["audio"] else "") + "/wv*"
    )
    timeout, ff = int(params.get("timeout", 900)), params.get("ffmpeg", "ffmpeg")
    vendor_only = str(params.get("vendor_only", "true")).lower() != "false"
    known = (
        json.loads(Path(params["durations"]).read_text())
        if params.get("durations")
        else {}
    )
    vids = [r for r in recs if r.origin == "vendor" or not vendor_only]
    if str(params.get("dry_run", "")).lower() == "true":
        _plan(
            [
                (v.url, v.origin, known.get(v.url) or url_seconds(binary, v.url))
                for v in vids
            ],
            p,
        )
        raise DryRun
    if not whole and not params.get("out_dir"):
        raise ValueError("out_dir is required to cut clips (or set whole=true)")
    out = Path(params["out_dir"]) if not whole else None
    if out:
        out.mkdir(parents=True, exist_ok=True)
    keep = Path(params["keep_video"]) if params.get("keep_video") else None
    clips: list[Clip] = []
    for i, d in enumerate(vids):
        if i and params.get("pause"):
            _sleep(float(params["pause"]))
        vid = media_stem(d.url)
        if out is None:  # whole: no download, the public url is what gets sent
            secs = known.get(d.url) or url_seconds(binary, d.url)
            clips.append(
                Clip(
                    id=sha(f"{d.url}|whole".encode())[:12],
                    url=d.url,
                    end_s=secs,
                    origin=d.origin,
                )
            )
            continue
        with tempfile.TemporaryDirectory() as td:
            file, err = download(binary, fmt, d.url, td, timeout)
            secs = file_seconds(file) if file else None
            if file is None or not secs:
                (out / f"{vid}.block.txt").write_text(
                    f"url: {d.url}\ngap: blocked\nerror: {err or 'unreadable video'}\n"
                )
                clips.append(
                    Clip(
                        id=sha(d.url.encode())[:12],
                        url=d.url,
                        origin=d.origin,
                        gap="blocked",
                    )
                )
                continue
            kept = keep / f"{vid}{file.suffix}" if keep else None
            for start, end in plan_segments(secs, p["seg"], p["overlap"]):
                dest = out / f"{vid}-{int(start * 10):06d}-{int(end * 10):06d}.mp4"
                if not cut(file, start, end - start, dest, p, ff):
                    continue  # ffmpeg could not cut this span: no clip, and no claim that it was empty
                w, h = dims(dest) or (None, None)
                clips.append(
                    Clip(
                        id=sha(f"{d.url}|{start:g}|{end:g}".encode())[:12], url=d.url, start_s=start, end_s=end,
                        file=str(dest), sha256=sha(dest.read_bytes()), origin=d.origin, width=w, height=h,
                        source_file=str(kept) if kept else None,
                    )
                )  # fmt: skip
            if kept:
                kept.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(file), kept)
    return clips
