"""Stateless helpers every HTML artifact of the kit shares: escaping, counts, CSS minifier, picture header sizes, the theme
snippet and the shrunk-picture copy. Nothing here reads a subject or a portfolio, so the subject site (`render`, `shell`) and the
cross-product site (`teardown_kit.cross.site`) import the same code and cannot drift.
"""

from __future__ import annotations

import html
import re
import struct
import subprocess
from pathlib import Path

# The saved choice wins, then the system setting; page.js writes the same key.
THEME = "try{var t=localStorage.getItem('tk-theme');if(t==='dark'||t==='light')document.documentElement.setAttribute('data-theme',t);else if(matchMedia('(prefers-color-scheme: dark)').matches)document.documentElement.setAttribute('data-theme','dark')}catch(e){}"


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def fmt(n) -> str:
    return f"{n:,}"


def words(s: str) -> int:
    return len(re.sub(r"<[^>]+>", " ", s).split())


def pl(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def img_size(path: Path) -> tuple[int, int]:
    """(width, height) of a JPEG, PNG, GIF or WebP file, read from its header."""
    b = Path(path).read_bytes()
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", b[16:24])
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", b[6:10])
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        if b[12:16] == b"VP8 ":  # lossy: 14-bit sizes after the frame start code
            w, h = struct.unpack("<HH", b[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if b[12:16] == b"VP8L":  # lossless: two 14-bit fields, each size minus one
            v = int.from_bytes(b[21:25], "little")
            return (v & 0x3FFF) + 1, (v >> 14 & 0x3FFF) + 1
        if b[12:16] == b"VP8X":  # extended: 24-bit canvas size minus one
            return tuple(int.from_bytes(b[i : i + 3], "little") + 1 for i in (24, 27))
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF or b[i + 1] == 0xFF:
            i += 1
            continue
        m = b[i + 1]
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", b[i + 5 : i + 9])
            return w, h
        i += (
            2
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7
            else 2 + struct.unpack(">H", b[i + 2 : i + 4])[0]
        )
    raise ValueError(f"no size in {path}")


def minify_css(css: str) -> str:
    """Comments out, runs of white space to one space, none around braces, semicolons, commas or after a colon; quoted strings untouched."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    parts = re.split(r"(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')", css)
    out = []
    for i, p in enumerate(parts):
        if i % 2:
            out.append(p)
            continue
        p = re.sub(r"\s+", " ", p)
        p = re.sub(r" ?([{};,]) ?", r"\1", p)
        p = re.sub(r": ", ":", p)
        out.append(p.replace(";}", "}"))
    return "".join(out).strip()


def shrink(src: Path, cache: Path, name: str, maxdim: int, quality: int = 60) -> Path:
    """A JPEG of `src` no larger than `maxdim` in `cache/<name>.jpg` (macOS `sips`, made once); `src` itself where sips is missing or fails."""
    dst = cache / f"{name}.jpg"
    if dst.exists():
        return dst
    cache.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(
            [
                "sips",
                "-s",
                "format",
                "jpeg",
                "-s",
                "formatOptions",
                str(quality),
                "-Z",
                str(maxdim),
                str(src),
                "--out",
                str(dst),
            ],
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        return src
    return dst if r.returncode == 0 and dst.exists() else src
