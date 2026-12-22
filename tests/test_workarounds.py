"""One regression per kit bug the 2026-12-22 subject runs worked around."""

import json
import re
import struct
from pathlib import Path

import pytest
import yaml

from teardown_kit import runner
from teardown_kit.contracts import Decision, SourceDoc
from teardown_kit.providers import claude_extract as ce
from teardown_kit.site.base import img_size

KIT = Path(__file__).parents[1]


def test_verify_accepts_what_site_decisions_writes_and_skips_patterns(tmp_path):
    row = {
        "id": "D01",
        "title": "t",
        "lens": "learning-design",
        "screen": "feedback",
        "pic": "corpus/screens/a.png",
        "term": {"lens": "learning-design", "id": "x", "name": "n", "definition": "d"},
        "term_new": None,
    }
    (tmp_path / "decisions.jsonl").write_text(json.dumps(row) + "\n")
    (tmp_path / "patterns.jsonl").write_text('{"id": "P01", "why_it_works": []}\n')
    assert runner.verify(tmp_path, Decision) == 1
    assert runner.verify(tmp_path / "absent", Decision) == 0


@pytest.mark.parametrize("template", ["template", "template-cross"])
def test_justfile_templates_escape_every_just_variable(template):
    """An unescaped `{{ yt }}` is read by copier as its own variable and renders empty."""
    asked = set(yaml.safe_load((KIT / template / "copier.yml").read_text()))
    text = (KIT / template / "src/justfile.jinja").read_text()
    bare = re.sub(r"\{\{ '.*?' \}\}", "", text)
    assert set(re.findall(r"\{\{\s*(\w+)", bare)) <= asked


WEBP = b"RIFF\0\0\0\0WEBP"


@pytest.mark.parametrize(
    "head",
    [
        b"GIF89a" + struct.pack("<HH", 640, 480),
        WEBP + b"VP8 " + bytes(10) + struct.pack("<HH", 640, 480),
        WEBP + b"VP8L" + bytes(5) + (639 | 479 << 14).to_bytes(4, "little"),
        WEBP + b"VP8X" + bytes(8) + b"\x7f\x02\x00\xdf\x01\x00",
    ],
    ids=["gif", "webp-lossy", "webp-lossless", "webp-extended"],
)
def test_img_size_reads_gif_and_webp(tmp_path, head):
    (tmp_path / "shot").write_bytes(head + bytes(8))
    assert img_size(tmp_path / "shot") == (640, 480)


def test_extract_takes_segments_given_as_mappings(tmp_path, monkeypatch):
    (tmp_path / "subject.yml").write_text(
        "segments:\n  - {id: teachers, note: K-12}\n  - parents: at home\n"
    )
    (tmp_path / "page.md").write_text("We help teachers grade.")
    item = {
        "open_code": "grades",
        "quote": "We help teachers grade.",
        "segment": "parents",
    }
    prompts = []

    def reply(binary, model, prompt, timeout, retries):
        prompts.append(prompt)
        return json.dumps([item])

    monkeypatch.setattr(ce, "_call", reply)
    doc = SourceDoc(
        id="a", url="https://x.test", file=str(tmp_path / "page.md"), sha256="x"
    )
    claims = ce.claude_extract([doc], {"subject_file": str(tmp_path / "subject.yml")})
    assert [c.segment for c in claims] == ["parents"]
    assert "teachers, parents" in prompts[0]
