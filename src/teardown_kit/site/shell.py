"""The page shell: one sticky tab bar, a strip for the journeys, the dialogs every page shares, and the two data blocks
(window.SK stamps and notes, window.EV claim quotes). The palette comes from `site.toml [palette]`, over the kit's defaults.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import evidence as ev
from .render import CLAIMS, ORIGIN_NOTE, USED_PICKS, esc, minify_css
from .stamp import CLAIM_KIND, KINDS

ASSETS = Path(__file__).resolve().parent.parent / "site_assets"
SUBJECT = ev.content()["site"]
FLOWS = ev.flows()
JS = (ASSETS / "page.js").read_text()
THEME = "try{var t=localStorage.getItem('tk-theme');if(t==='dark'||t==='light')document.documentElement.setAttribute('data-theme',t);else if(matchMedia('(prefers-color-scheme: dark)').matches)document.documentElement.setAttribute('data-theme','dark')}catch(e){}"
NAV_LABEL = {
    "index": "Overview",
    "map": "Map",
    "journeys": "Journeys",
    "stages": "Stages",
    "patterns": "Patterns",
    "decisions": "Decisions",
    "collisions": "Collisions",
    "distribution": "Distribution",
    "gaps": "Gaps",
    "evidence": "Evidence",
    "gallery": "Gallery",
    "method": "Method",
    "mobile": "Mobile",
}
JOURNEY_KEYS = {f["key"] for f in FLOWS}
HREF = {"journeys": FLOWS[0].get("page", "index.html")} if FLOWS else {}


def _palette() -> str:
    """The subject's CSS variables, declared once per scheme over the kit's defaults."""
    p = ev.CFG.palette
    out = ""
    for scheme in ("light", "dark"):
        rows = p.get(scheme, {})
        if not rows:
            continue
        sel = ":root" if scheme == "light" else ':root[data-theme="dark"]'
        out += sel + "{" + "".join(f"--{k}:{v};" for k, v in rows.items()) + "}\n"
    return out


CSS = minify_css((ASSETS / "page.css").read_text() + "\n" + _palette())


def tab_of(key: str) -> str:
    return "journeys" if key in JOURNEY_KEYS else key


def nav(key: str) -> str:
    cur = tab_of(key)
    tabs = "".join(
        f'<a href="{HREF.get(k, k + ".html")}"{" aria-current=page" if k == cur else ""}>{esc(NAV_LABEL[k])}</a>'
        for k in ev.CFG.pages
        if k in NAV_LABEL
    )
    mark = SUBJECT.get("mark") or (SUBJECT.get("name") or "?")[0].upper()
    return (
        f'<header class="top"><a class="brand" href="index.html"><i aria-hidden="true">{esc(mark)}</i>{esc(SUBJECT.get("name", SUBJECT["title"]))} teardown</a>'
        f'<nav class="tabs" aria-label="Pages">{tabs}</nav><div class="tools"><button class="btn" id="theme" type="button" aria-pressed="false">Dark</button></div></header>'
    )


def subnav(key: str) -> str:
    if key not in JOURNEY_KEYS:
        return ""
    links = "".join(
        f'<a href="{f.get("page", f["key"] + ".html")}"{" aria-current=page" if f["key"] == key else ""}>{esc(f["label"])}</a>'
        for f in FLOWS
    )
    return f'<div class="sub"><span class="lab">Journeys by who walks them:</span>{links}</div>'


def sk_block(main: str) -> str:
    """Stamp definitions, origin notes and the provenance of the picks and claims shown on this page."""
    picks = {
        i: USED_PICKS[i]
        for i in set(re.findall(r'data-pick="([0-9a-f]+)"', main))
        if i in USED_PICKS
    }
    sk = {
        "stamps": {k: list(v) for k, v in KINDS.items()},
        "claimKind": CLAIM_KIND,
        "origin": ev.LABEL,
        "note": ORIGIN_NOTE,
        "picks": picks,
    }
    ids = sorted(set(re.findall(r'data-ev="([\w-]+)"', main)))
    evd = {
        i: [
            " ".join(CLAIMS[i]["quote"].split()),
            CLAIMS[i]["source_url"],
            CLAIMS[i]["origin"],
            str(CLAIMS[i].get("stage") or ""),
            str(CLAIMS[i].get("segment") or ""),
        ]
        for i in ids
    }
    j = lambda o: json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
    return f"window.SK={j(sk)};window.EV={j(evd)};"


DIALOGS = (
    '<dialog id="zoom" aria-label="Enlarged screen"><div class="zinner"><div id="zoomimg"></div><div id="zoomside"><div id="zstamp"></div><h3 id="zcap"></h3><p id="zprov" class="small"></p>'
    '<div class="zbar"><a id="zoomfull" class="btn" href="#" target="_blank" rel="noopener">Open the source</a><button class="btn" id="zprev" type="button">Previous</button>'
    '<button class="btn" id="znext" type="button">Next</button><button class="btn" id="zclose" type="button">Close</button></div><p id="zpos" class="small muted"></p></div></div></dialog>'
    '<aside id="side" aria-hidden="true" aria-label="Claim quote"><header><span id="sk"></span><h2 id="st"></h2><button class="btn" id="sclose" type="button">Close</button></header><div id="sbody"></div></aside>'
    '<div id="scrim"></div>'
)


def wrap_page(key: str, title: str, main: str, desc: str = "") -> str:
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} | {esc(SUBJECT["title"])}</title>'
        f'<meta name="description" content="{esc(desc or SUBJECT.get("sub", ""))[:200]}"><meta name="color-scheme" content="light dark"><script>{THEME}</script><style>{CSS}</style></head>'
        f'<body data-page="{key}"><a class="skip" href="#main">Skip to content</a>{nav(key)}{subnav(key)}<main id="main" class="page">{main}</main>{DIALOGS}'
        f"<script>{sk_block(main)}</script><script>{JS}</script></body></html>"
    )
