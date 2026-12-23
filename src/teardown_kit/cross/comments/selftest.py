"""The guards the comments pipeline relies on: `teardown-kit cross comments selftest`."""

import tempfile
from pathlib import Path

from .collect import mask, stored_row
from .corpus import informative, pool
from .labels import label, ranked
from .quotes import opening


def main():
    assert informative("the app crashes every time") and not informative(
        "very nice app"
    )
    assert informative("一点也不好用账号没有保障")
    assert (
        stored_row("p", {"id": "x", "quote": "source url: https://a fetched: today"})
        is None
    )

    # ranked topics: at most three, `none` wins outright, `general` only alone
    def yes(**p):
        return {f"t_{k}": {"noul": v} for k, v in p.items()}

    assert ranked(
        yes(access=0.9, general=0.8, price=0.95, ads=0.75, content=0.71), "noul", 0.7
    ) == [("price", 0.95), ("access", 0.9), ("ads", 0.75)]
    assert ranked(yes(general=0.8), "noul", 0.7) == [("general", 0.8)]
    assert (
        ranked(
            {"topic": {"choice": "none", "probabilities": {"none": 0.6, "price": 0.4}}},
            "choice",
            0.2,
        )
        == []
    )

    # speaker: the judge's answer, else an app built for one role; promotion from the web is not counted
    ans = yes(access=0.9) | {
        "kind": {
            "choice": "complaint",
            "probabilities": {"complaint": 0.9, "none": 0.1},
        },
        "speaker": {"choice": "unknown", "probabilities": {"unknown": 0.9}},
        "promo": {"noul": 0.95},
    }
    cfg = {"actor_by_app": {"a": "parent"}, "actor_by_community": {}}
    got = label({"source": "reddit", "app": "a"}, ans, "noul", 0.7, cfg)
    assert (got["actor"], got["actor_basis"], got["flag"]) == (
        "parent",
        "single-role app",
        "promotional",
    ), got
    assert got["tags"] == [["access", "complaint", 0.9]]
    assert label({"source": "google_play"}, ans, "noul", 0.7, cfg)["flag"] is None

    long = "please add an offline mode for revision because our connection at school drops every afternoon and the lessons stop half way through, so my class cannot finish the quiz before the bell and we lose the marks we already had"
    with tempfile.TemporaryDirectory() as td:
        own = Path(td) / "own.jsonl"
        own.write_text(
            f'{{"id": "a", "text": "{long}"}}\n{{"id": "b", "text": "{long} and more"}}\n'
            '{"id": "c", "text": "a copy from a mirror", "url": "https://alt-hn.vercel.app/item/1"}\n'
            '{"id": "d", "text": "so proud of this launch", "url": "https://www.linkedin.com/posts/selftest_launch"}\n'
        )
        rows = pool(
            Path(td),
            {
                "product": [
                    {"key": "selftest", "files": [own.name], "vendor": "^selftest"}
                ]
            },
        )
    assert [r["id"] for r in rows] == ["file:a", "file:d"], (
        rows
    )  # near-copy and mirror dropped
    assert rows[1]["flag"] == "vendor_run"

    assert (
        mask({"text": "call +254 712 345 678 or a.b@x.co.ke, 85 questions in 2026"})[
            "text"
        ]
        == "call [removed] or [removed], 85 questions in 2026"
    )
    assert opening("x" * 100) == "x" * 100 and len(opening("word " * 100)) <= 240
    print("ok")
