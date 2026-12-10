"""ffmpeg/ffprobe/yt-dlp helpers shared by the screen and video providers (leaf helper, not a provider)."""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse

PTS = re.compile(r"pts_time:([\d.]+)")
FRAG = re.compile(r"[#&]v=([\w.-]+)")
QUERY_V = re.compile(r"(?:^|&)v=([\w.-]+)")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def media_stem(url: str) -> str:
    """A stable file stem for a media URL: the `#v=` fragment (a direct mp4 has no id of its own, and the servers never
    see the fragment), else the `v=` query (YouTube), else the path's stem, else a hash."""
    if m := FRAG.search(url):
        return m.group(1)
    u = urlparse(url)
    if m := QUERY_V.search(u.query):
        return m.group(1)
    return re.sub(r"[^\w.-]+", "_", Path(u.path).stem) or sha(url.encode())[:12]


def dims(path: Path | str, probe: str = "ffprobe") -> tuple[int, int] | None:
    r = subprocess.run(
        [probe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
        check=False, capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    try:
        w, h = r.stdout.strip().split(",")[:2]
        return int(w), int(h)
    except ValueError:
        return None


def ffmpeg(
    args: list[str], binary: str = "ffmpeg", timeout: int = 600
) -> subprocess.CompletedProcess:
    r = subprocess.run(
        [binary, "-y", "-hide_banner", *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return r


def crop_jpg(src: Path, dst: Path, y: int, h: int, binary: str = "ffmpeg") -> bool:
    """Write rows y..y+h of src as JPEG. False when ffmpeg failed."""
    r = ffmpeg(
        [
            "-v",
            "error",
            "-i",
            str(src),
            "-vf",
            f"crop=iw:{h}:0:{y}",
            "-frames:v",
            "1",
            "-q:v",
            "3",
            str(dst),
        ],
        binary,
    )
    return r.returncode == 0 and dst.exists()


def pick_frames(
    src: Path | str,
    into: Path | str,
    select: str,
    scale: str = "",
    binary: str = "ffmpeg",
    window: tuple[float, float] | None = None,
) -> list[tuple[Path, float]]:
    """JPEGs the ffmpeg `select` expression keeps from src, as (file, seconds). `window` = (start, length) reads only
    that stretch first, and the seconds then count from its start."""
    seek = ["-ss", f"{window[0]:g}", "-t", f"{window[1]:g}"] if window else []
    r = ffmpeg(
        [*seek, "-i", str(src), "-vf", f"select={select}{scale},showinfo", "-fps_mode", "vfr", "-q:v", "3", f"{into}/f%04d.jpg"],
        binary,
    )  # fmt: skip
    times = [float(t) for t in PTS.findall(r.stderr)]
    return list(zip(sorted(Path(into).glob("f*.jpg")), times, strict=False))


def download(
    binary: list[str], fmt: str, url: str, into: Path | str, timeout: int
) -> tuple[Path | None, str | None]:
    """yt-dlp one video into `into` as v.<ext>: (file, None), or (None, why it failed)."""
    try:
        r = subprocess.run(
            [*binary, "-f", fmt, "--no-playlist", "-o", f"{into}/v.%(ext)s", url],
            check=False, capture_output=True, text=True, timeout=timeout,
        )  # fmt: skip
        err = (r.stderr or r.stdout)[-300:] if r.returncode else None
    except subprocess.TimeoutExpired:
        err = f"timeout after {timeout}s"
    vids = [p for p in Path(into).glob("v.*") if p.suffix not in (".part", ".ytdl")]
    if err or not vids:
        return None, err or "no file downloaded"
    return vids[0], None


def file_seconds(path: Path | str, probe: str = "ffprobe") -> float | None:
    """Length of a local video in seconds."""
    r = subprocess.run(
        [probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        check=False, capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def url_seconds(binary: list[str], url: str, timeout: int = 120) -> float | None:
    """A video's length from yt-dlp's metadata (no download, no cost); None when it cannot be told."""
    try:
        r = subprocess.run(
            [*binary, "--skip-download", "--no-playlist", "--print", "duration", url],
            check=False, capture_output=True, text=True, timeout=timeout,
        )  # fmt: skip
        return float(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return None
