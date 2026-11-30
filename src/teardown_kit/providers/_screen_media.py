"""ffmpeg/ffprobe helpers shared by the screen providers (leaf helper, not a provider)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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
