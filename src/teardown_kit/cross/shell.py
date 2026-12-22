"""The page shell every cross page shares (tab bar, stylesheet, theme, drawer), which pages a portfolio has, and the words its prose may not use."""

from __future__ import annotations

import json
import re
from pathlib import Path

from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.site import stamp as st
from teardown_kit.site.base import THEME, esc, minify_css

ASSETS = Path(__file__).resolve().parent.parent / "site_assets" / "cross"
NAV = {
    "index": "Overview",
    "jobs": "Jobs",
    "grid": "Decision grid",
    "backlog": "Backlog",
    "weights": "Re-weight",
    "whitespace": "Whitespace",
    "method": "Method",
}
PAGES = tuple(NAV)

BANNED = re.compile(
    r"\b(seamless(ly)?|leverag(e|es|ed|ing)|robust|delve|game-?changer|cutting-edge|revolutionary|holistic)\b",
    re.IGNORECASE,
)
# a bare `None` is a Python value printed into a page; "None of the products ..." is English prose and passes
RENDER_ACCIDENT = re.compile(
    r"\b(None(?!\s+(?:of|are|is|has|have|was|were|can|do|does|did|will|would|could|should)\b)|NaN|undefined|nan|TODO|lorem)\b"
)


def money_file(subject_dir: Path) -> Path:
    return subject_dir / "money" / "money.toml"


def playbooks_file(p: Portfolio) -> Path:
    return p.data / "playbooks.toml"


def nav_for(p: Portfolio) -> dict[str, str]:
    """The tabs of this portfolio: Money once any subject has `money/money.toml`, Playbooks once `data/playbooks.toml` is also there."""
    nav = dict(NAV)
    method = nav.pop("method")
    if any(money_file(s.path).is_file() for s in p.subjects):
        nav["money"] = "Money"
        if playbooks_file(p).is_file():
            nav["playbooks"] = "Playbooks"
    nav["method"] = method
    return nav


def head(title: str, lede: str, read: bool = True) -> str:
    return f'<div class="head"><h1>{esc(title)}</h1><p>{st.stamp("read") + " " if read else ""}{lede}</p></div>'


def _palette(p: Portfolio) -> str:
    out = ""
    for scheme in ("light", "dark"):
        rows = p.cfg.get("palette", {}).get(scheme, {})
        if rows:
            out += (
                (":root" if scheme == "light" else ':root[data-theme="dark"]')
                + "{"
                + "".join(f"--{k}:{v};" for k, v in rows.items())
                + "}\n"
            )
    return out


def page_shell(
    p: Portfolio,
    nav: dict[str, str],
    key: str,
    title: str,
    main: str,
    desc: str = "",
    scripts=(),
    body: str = "",
    data=None,
) -> str:
    css = minify_css((ASSETS / "page.css").read_text() + "\n" + _palette(p))
    js = (ASSETS / "page.js").read_text()
    extra = "".join(
        f"<script>{(ASSETS / name).read_text()}</script>" for name in scripts
    )
    tabs = "".join(
        f'<a href="{k}.html"{" aria-current=page" if k == key else ""}>{esc(t)}</a>'
        for k, t in nav.items()
    )
    sk = {"stamps": {k: list(v) for k, v in st.KINDS.items()}}
    mark = p.cfg.get("portfolio", {}).get("mark", "X")
    drawer = (
        ""
        if key == "weights"
        else '<aside id="side" aria-hidden="true" aria-label="Detail"><header><h2 id="st"></h2><button class="btn" id="sclose" type="button">Close</button></header><div id="sbody"></div></aside><div id="scrim"></div>'
    )
    blob = (
        f"<script>window.RWDATA={json.dumps(data, ensure_ascii=False).replace('</', '<\\/')};</script>"
        if data is not None
        else ""
    )
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} | {esc(p.site_title)}</title>'
        f'<meta name="description" content="{esc(desc)[:200]}"><meta name="color-scheme" content="light dark"><script>{THEME}</script><style>{css}</style></head>'
        f'<body data-page="{key}"><a class="skip" href="#main">Skip to content</a>'
        f'<header class="top"><a class="brand" href="index.html"><i aria-hidden="true">{esc(mark)}</i>Cross-product teardown</a><nav class="tabs" aria-label="Pages">{tabs}</nav>'
        f'<div class="tools"><button class="btn" id="theme" type="button" aria-pressed="false">Dark</button></div></header>'
        f'<main id="main" class="page">{main}</main>{body}{drawer}'
        f"<script>window.SK={json.dumps(sk, ensure_ascii=False)};</script>{blob}<script>{js}</script>{extra}</body></html>"
    )
