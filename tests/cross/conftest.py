"""The example portfolio (tests/cross/fixtures/example): two tiny fake subjects whose numbers can be worked out by hand.

alpha has a patterns file and decisions D01-D04; beta has no patterns file, only a brief that its patterns are derived from, and decisions
D01-D03. The pictures are real PNGs written here (a header-only file would not exercise the crop code).
"""

from __future__ import annotations

import shutil
import struct
import zlib
from pathlib import Path

import pytest

from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.portfolio import Portfolio

FIXTURE = Path(__file__).parent / "fixtures" / "example"
PICTURES = {
    "alpha": [
        "corpus/screens/s1.png",
        "corpus/screens-app/app1.png",
        "corpus/screens-3p/tp1.png",
    ],
    "beta": ["corpus/screens/s1.png"],
}


def png(path: Path, w: int = 64, h: int = 40) -> None:
    rows = b"".join(
        b"\x00" + bytes((x * 4 + y) % 256 for x in range(w) for _ in range(3))
        for y in range(h)
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


@pytest.fixture()
def root(tmp_path) -> Path:
    dst = tmp_path / "example"
    shutil.copytree(FIXTURE, dst)
    for s, files in PICTURES.items():
        for f in files:
            png(dst / s / f)
    return dst


@pytest.fixture()
def an(root) -> Analysis:
    return Analysis(Portfolio.load(root))


@pytest.fixture()
def edit():
    """Replace text in one of the portfolio's files; the replacement must hit, so a stale test fails loudly."""

    def do(root: Path, rel: str, old: str, new: str) -> None:
        f = root / rel
        text = f.read_text()
        assert old in text, f"{old!r} not in {rel}"
        f.write_text(text.replace(old, new, 1))

    return do
