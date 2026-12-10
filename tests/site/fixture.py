"""A tiny but complete subject for the site tests: two pages of a journey, two claims, two pictures, one pick, one pattern,
one decision, one collision, one map hand-off. It is built on disk so the tests exercise the real loaders, not mocks.
"""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

VID = "ABCDEFGHIJK"
PNG = b"\x89PNG\r\n\x1a\n"


def _png(path: Path, w: int = 64, h: int = 64) -> None:
    """A real PNG big enough to be useful (img_size reads the IHDR; the check refuses a file under 500 bytes)."""
    seed = 12345
    rows = []
    for _ in range(h):
        row = bytearray(w * 3)
        for i in range(len(row)):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            row[i] = seed >> 16 & 0xFF
        rows.append(b"\x00" + bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        PNG
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def make(tmp: Path, third_party_label: str = "THIRD-PARTY") -> Path:
    """Write the fixture subject under `tmp` and return it."""
    subject = tmp / "subject"
    site = subject / "site"
    site.mkdir(parents=True, exist_ok=True)
    (site / "site.toml").write_text(f"""
[subject]
name = "Fixture"
full = "Fixture Product"
as_of = "2026-12-10"
title = "Fixture, screen by screen"
sub = "A tiny subject that exercises the site kit."
owner = "Reader"
mark = "F"

[pages]
order = ["index", "map", "journeys", "stages", "patterns", "decisions", "collisions", "gaps", "evidence", "gallery", "method"]

[[origin]]
key = "site"
label = "Vendor site"
sets = [{{ dir = "claims", assign = "assign", medium = "page" }}]

[[origin]]
key = "tp"
label = "Third-party"
sets = [{{ dir = "claims-3p", medium = "page" }}]

[stamp.claim]
site = "stated"
tp = "tp"

[stamp.picture]
page = "stated"
video = "stated"
tp = "tp"

[stamp.label]
tp = "{third_party_label}"

[[picture]]
kind = "records"
dir = "screens"
key = "{{file}}"
origin = "page"
label = "caption"
rules = [{{ prefix = "tp-", origin = "tp" }}]

[[picture]]
kind = "frames"
dirs = ["evidence/moments.frames/img"]
key = "fr-{{stem}}"
origin = "video"
pack_path = "out/replicate/img/frame-{{stem}}.jpg"

[[videos.source]]
dir = "sources-video"
origin = "video"
id = "v"

[picks]
files = ["best.jsonl"]
frames = ["evidence/moments.frames/img"]
key = "fr-{{stem}}"
[picks.origin]
vendor = "video"
third_party = "tp"

[moments]
clips = ["moments"]
frames_judged = []

[checks]
artifact_counts = false

[stages]
axis = "evidence/blocks/axis.json"
offaxis = "offaxis"
gates = "evidence/gates.json"

[decisions]
min_rows = 1
max_rows = 80
min_result_share = 0.0
[decisions.actors]
teacher = "Teacher"
[decisions.screens]
feedback = "Feedback"
[decisions.elements]
badge = "Badge"
[decisions.lens_label]
"product-design-edtech" = "Product design"
""")

    (site / "content.toml").write_text("""
[verdict]
lead = "The fixture's one finding [c:aaaa1111-01]."
second = "What it means [OUR READ]."
bottom = "One claim and one third-party page."

[[flow]]
key = "teacher"
page = "teacher.html"
label = "Teacher"
who = "A teacher walking two steps"
gap = "missing-view"

[[step]]
flow = "teacher"
n = 1
title = "See the badge"
lead = "The screen shows a confidence badge [c:aaaa1111-01]."
stage = "k1"
claims = ["aaaa1111-01"]
screens = ["screens/page-1.png"]
patterns = ["P01"]

[[step]]
flow = "teacher"
n = 2
title = "Correct it"
lead = "What we could not see [c:aaaa1111-02]."
stage = "k2"
claims = ["aaaa1111-02"]
gap = "missing-view"

[[gap]]
id = "missing-view"
kind = "credentials"
title = "The second screen"
why = "No account was given."
unlock = "A demo login."
claims = ["aaaa1111-02"]
stage = "k2"

[[loop]]
id = "badge"
title = "A badge before the decision"
text = "The badge is shown before the teacher acts [c:aaaa1111-01]."
claims = ["aaaa1111-01"]
handoffs = [1]
patterns = ["P01"]

[[finding]]
lens = "Product design"
answer = "The badge works [c:bbbb2222-01]."
gap = "The correction screen is a gap."
page = "teacher.html"
claims = ["bbbb2222-01"]

[kuze_note]
text = ["Show the number before the action. [OUR READ]"]

[moment_label.screen]
marked_answer = "a marked answer"

[moment_label.state]
final = "the final state"

[moment_label.step]
none = "not a step"
""")

    (site / "map.toml").write_text("""
[[zone]]
id = "people"
label = "People"
x = 10
y = 10
w = 220
h = 200

[[zone]]
id = "systems"
label = "Systems"
x = 280
y = 10
w = 200
h = 200

[[node]]
id = "teacher"
zone = "people"
kind = "person"
name = "Teacher"
sub = "Who marks"
mark = "T"
side = "l"
x = 20
y = 30
w = 170
h = 54

[[node]]
id = "product"
zone = "systems"
kind = "system"
name = "The product"
sub = "Marks the answer"
x = 290
y = 30
w = 180
h = 44

[[handoff]]
n = 1
title = "A suggestion reaches the teacher"
kind = "P"
from = "product"
to = "teacher"
screen = "live"
passes = "A suggested comment [c:aaaa1111-01]."
travels = "In the marking screen [c:aaaa1111-01]."
hurts = "The teacher must check it [c:aaaa1111-02]."
claims = ["aaaa1111-01"]
screens = ["screens/page-1.png"]
stages = ["k1"]
steps = ["teacher:1"]
patterns = ["P01"]
legs = [{ a = "product.l", b = "teacher.r" }]
""")

    (site / "decisions.toml").write_text("""
[[decision]]
id = "D01"
pic = "screens/page-1.png"
box = [10.0, 10.0, 40.0, 30.0]
title = "A confidence badge before the action"
element = "badge"
lens = "product-design-edtech"
actor = "teacher"
screen = "feedback"
seen = "screen"
what = "The suggestion carries its confidence [c:aaaa1111-01]."
why = "The number sets how long the teacher looks."
why_claims = []
claims = ["aaaa1111-01"]
term = "product-design-edtech:quality-disclosure"
term_new = ""
patterns = ["P01"]
stage = "k1"
handoffs = [1]
kuze = "A small band pill above the action."
note = ""
""")

    (site / "collisions.toml").write_text("""
intro = "{n} card where two stakeholders pull on one object"

[[card]]
id = "badge"
title = "The badge both sides want"
object = "The confidence badge"
left_label = "Teacher"
right_label = "Vendor"
involved = ["teacher"]
pictures = ["screens/page-1.png"]
object_claims = ["aaaa1111-01"]

[[card.left]]
who = "teacher"
text = "A number that is honest."
claims = ["aaaa1111-01"]

[[card.right]]
who = "vendor"
text = "A number that looks certain."
claims = ["bbbb2222-01"]

[card.lever]
text = "The badge shows a percentage and a cross."
claims = ["aaaa1111-01"]
read = true
read_note = "Our reading of the lever."

[card.quote]
claim = "bbbb2222-01"
text = "a third-party claim about a number"
""")

    # ---------------------------------------------------------------- evidence
    ev = subject / "evidence"
    _jsonl(
        ev / "claims" / "all.jsonl",
        [
            {
                "id": "aaaa1111-01",
                "quote": "A suggested comment carries how sure the model is in a pill.",
                "source_url": "https://fixture.test/page",
                "source_file": "corpus/page.md",
                "open_code": "code-a",
            },
            {
                "id": "aaaa1111-02",
                "quote": "The teacher can throw the suggestion out with a cross.",
                "source_url": "https://fixture.test/page",
                "source_file": "corpus/page.md",
                "open_code": "code-b",
            },
        ],
    )
    _jsonl(
        ev / "claims-3p" / "all.jsonl",
        [
            {
                "id": "bbbb2222-01",
                "quote": "The pilot found a third-party claim about a number that teachers trusted.",
                "source_url": "https://pilot.test/report",
                "source_file": "corpus/pilot.md",
                "open_code": "code-c",
            },
        ],
    )
    _jsonl(
        ev / "assign" / "all.jsonl",
        [
            {"claim_id": "aaaa1111-01", "block_id": "k1", "confidence": 0.9},
            {"claim_id": "aaaa1111-02", "block_id": "k2", "confidence": 0.8},
        ],
    )
    (ev / "blocks").mkdir(parents=True, exist_ok=True)
    (ev / "blocks" / "axis.json").write_text(
        json.dumps(
            {
                "axis": "the steps of a marking workflow",
                "blocks": [
                    {
                        "id": "k1",
                        "name": "Suggest",
                        "definition": "The model suggests a comment.",
                    },
                    {
                        "id": "k2",
                        "name": "Correct",
                        "definition": "The teacher corrects the model.",
                    },
                ],
            }
        )
    )
    (ev / "gates.json").write_text(
        json.dumps(
            {
                "mece": {
                    "ok": True,
                    "blocks": 2,
                    "max_share": 0.6,
                    "min_count": 1,
                    "on_axis": 2,
                    "off_axis": 0,
                },
                "grounded_quotes": {"total_checked": 2, "total_ungrounded": 0},
                "lineage_grounded": {"sources": 1, "edges": 1, "failures": 0},
            }
        )
    )
    _jsonl(
        ev / "sources" / "all.jsonl",
        [{"id": "page", "url": "https://fixture.test/page", "file": "corpus/page.md"}],
    )
    _jsonl(
        ev / "sources-3p" / "all.jsonl",
        [
            {
                "id": "report",
                "url": "https://pilot.test/report",
                "file": "corpus/pilot.md",
            }
        ],
    )
    _jsonl(
        ev / "sources-video" / "all.jsonl",
        [
            {
                "id": VID,
                "url": f"https://www.youtube.com/watch?v={VID}",
                "file": f"corpus/video/{VID}.md",
            }
        ],
    )
    (subject / "corpus").mkdir(parents=True, exist_ok=True)
    (subject / "corpus" / "page.md").write_text(
        "A suggested comment carries how sure the model is in a pill. The teacher can throw the suggestion out with a cross."
    )
    (subject / "corpus" / "pilot.md").write_text(
        "The pilot found a third-party claim about a number that teachers trusted."
    )

    _png(subject / "screens" / "page-1.png")
    _png(subject / "screens" / "tp-1.png")
    _jsonl(
        ev / "screens" / "all.jsonl",
        [
            {
                "id": "page-1",
                "file": "screens/page-1.png",
                "url": "https://fixture.test/page",
                "caption": "The marking screen",
                "width": 8,
                "height": 8,
            },
            {
                "id": "tp-1",
                "file": "screens/tp-1.png",
                "url": "https://pilot.test/report",
                "caption": "The pilot's screen",
                "width": 8,
                "height": 8,
            },
        ],
    )

    frame = f"{VID}-000010"
    _png(ev / "moments.frames" / "img" / f"{frame}.jpg")
    _jsonl(
        ev / "best.jsonl",
        [
            {
                "id": "pick1",
                "file": f"evidence/moments.frames/img/{frame}.jpg",
                "source_video": f"https://www.youtube.com/watch?v={VID}",
                "link": f"https://www.youtube.com/watch?v={VID}&t=1s",
                "t_seconds": 1,
                "clip_start_s": 0,
                "clip_end_s": 10,
                "clip_confidence": 0.9,
                "by": "step",
                "value": "marked_answer",
                "rank": 1,
                "score": 1.0,
                "origin": "vendor",
                "flags": [],
                "answers": {
                    "screen": {"value": "marked_answer", "confidence": 0.9},
                    "state": {"value": "final", "confidence": 0.8},
                    "live_ui": {"value": 0.9},
                    "legible": {"value": 0.8},
                },
                "clip_answers": {"live_ui": {"value": 0.8}},
            }
        ],
    )
    out = subject / "out" / "replicate"
    out.mkdir(parents=True, exist_ok=True)
    (out / "patterns.jsonl").write_text(
        json.dumps(
            {
                "id": "P01",
                "title": "Show confidence before the action",
                "lens": "product-design-edtech",
                "priority": 1,
                "effort": "S",
                "screens": ["screens/page-1.png"],
                "video": None,
                "what_it_does": "A badge shows the number before the teacher acts.",
                "why_it_works": ["aaaa1111-01"],
                "kuze_version": "A small pill above the action.",
                "correction_path": "The teacher can correct the badge.",
            }
        )
        + "\n"
    )
    return subject
