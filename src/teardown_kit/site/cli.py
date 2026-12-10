"""`teardown-kit site` commands: build | check | selftest.

  build    read the subject folder and `site.toml`, write the site (plus out/data.json)
  check    read the built site back against the evidence, the map, the decisions and the content
  selftest break a copy of the built site one defect at a time and require the check to fail each time

The site is generated from the subject's evidence; nothing subject-specific is in this package. See docs/site-guide.md.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def register(sub) -> None:
    """Add the `site` command to an argparse subparsers object (called by teardown_kit.cli)."""
    p = sub.add_parser(
        "site", help="build, check and self-test the subject's HTML teardown site"
    )
    sp = p.add_subparsers(dest="site_cmd", required=True)

    b = sp.add_parser(
        "build", help="build the site from the subject folder's site.toml"
    )
    b.add_argument(
        "--subject",
        type=Path,
        default=Path("."),
        help="the subject folder (default: .)",
    )
    b.add_argument(
        "--site-dir",
        type=Path,
        help="the folder holding site.toml (default: <subject>/site)",
    )
    b.add_argument(
        "--out", type=Path, help="output folder (default: <subject>/out/site)"
    )
    b.set_defaults(func=run)

    c = sp.add_parser("check", help="check a built site against the evidence")
    c.add_argument("--subject", type=Path, default=Path("."))
    c.add_argument("--site-dir", type=Path)
    c.add_argument(
        "--out", type=Path, help="the built site (default: <subject>/out/site)"
    )
    c.set_defaults(func=run)

    s = sp.add_parser(
        "selftest",
        help="break a copy of the site one defect at a time and require the check to fail each",
    )
    s.add_argument("--subject", type=Path, default=Path("."))
    s.add_argument("--site-dir", type=Path)
    s.add_argument("--out", type=Path)
    s.set_defaults(func=run)

    d = sp.add_parser(
        "decisions", help="write out/replicate/decisions.{jsonl,md} from decisions.toml"
    )
    d.add_argument("--subject", type=Path, default=Path("."))
    d.add_argument("--site-dir", type=Path)
    d.set_defaults(func=run)


def run(a: argparse.Namespace) -> int:
    from . import build as b

    if a.site_cmd == "build":
        return b.build(a.subject, a.site_dir, a.out)
    if a.site_cmd == "check":
        from .check import check

        return check(a.subject, a.site_dir, a.out if hasattr(a, "out") else None)
    if a.site_cmd == "decisions":
        from .build import bind

        cfg = bind(a.subject, a.site_dir)
        from . import decisions as dc

        pack = cfg.out / "replicate"
        pack.mkdir(parents=True, exist_ok=True)
        (pack / "decisions.jsonl").write_text(dc.jsonl_text())
        (pack / "decisions.md").write_text(dc.md_text())
        print(f"{len(dc.rows())} decisions -> {pack}")
        return 0
    from .selftest import selftest

    return selftest(a.subject, a.site_dir, a.out)
