"""Build the site: bind the subject's config, load the evidence, render every enabled page, write it out.

The page modules read the evidence once at import, so this module binds `site.toml` first and imports them after; a second build
in the same process reloads them (the package is stateless apart from that).
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

from . import evidence as ev
from . import stamp
from .config import Config

PAGE_MODULES = (
    "teardown_kit.site.render",
    "teardown_kit.site.pages",
    "teardown_kit.site.shell",
    "teardown_kit.site.decview",
    "teardown_kit.site.mapview",
    "teardown_kit.site.numbers",
    "teardown_kit.site.decisions",
    "teardown_kit.site.check",
)


def _reload_pages() -> None:
    import teardown_kit.site as pkg

    for m in PAGE_MODULES:
        sys.modules.pop(m, None)
        name = m.rsplit(".", 1)[-1]
        if hasattr(pkg, name):
            delattr(
                pkg, name
            )  # `from . import pages` reads the package attribute, not only sys.modules


def bind(
    subject: Path, site_dir: Path | None = None, out: Path | None = None
) -> Config:
    cfg = Config.load(Path(subject), site_dir)
    ev.load(cfg, out)
    stamp.configure(cfg)
    _reload_pages()
    return cfg


def build(subject: Path, site_dir: Path | None = None, out: Path | None = None) -> int:
    cfg = bind(subject, site_dir, out)
    from . import numbers
    from . import pages as P

    data = numbers.build()
    numbers.write(ev.SITE_OUT.parent / "data.json")

    from . import decview, mapview, shell

    if ev.SITE_OUT.exists():
        shutil.rmtree(ev.SITE_OUT)
    ev.SITE_OUT.mkdir(parents=True)

    built: dict[str, tuple[str, str]] = {}
    for key in cfg.pages:
        if key == "journeys":
            if not P.FLOWS:
                raise SystemExit(
                    "the journeys page is enabled but content.toml has no [[flow]]"
                )
            for f in P.FLOWS:
                built[f["key"]] = (f["label"], P.page_flow(f["key"]))
            continue
        if key == "index":
            built[key] = ("Overview", P.page_index())
        elif key == "stages":
            built[key] = ("Stages", P.page_stages())
        elif key == "patterns":
            built[key] = ("Patterns", P.page_patterns())
        elif key == "collisions":
            built[key] = ("Collisions", P.page_collisions())
        elif key == "distribution":
            built[key] = ("Distribution", P.page_distribution())
        elif key == "gaps":
            built[key] = ("Gaps", P.page_gaps())
        elif key == "method":
            built[key] = ("Method", P.page_method())
        elif key == "mobile":
            built[key] = ("Mobile", P.page_mobile())
        elif key == "map":
            built[key] = ("Interaction map", mapview.page_map())
        elif key == "decisions":
            built[key] = ("Design decisions", decview.page_decisions())
        elif key in ("gallery", "evidence"):
            continue
        else:  # pragma: no cover - config validates the page names
            raise SystemExit(f"no builder for page {key}")

    # the gallery shows every picture the other pages drew, so it comes after them; the evidence page is last of all
    import collections

    if "gallery" in cfg.pages:
        built["gallery"] = ("Gallery", P.page_gallery())
    cited_by: dict[str, set] = collections.defaultdict(set)
    for key, (_, html) in built.items():
        for i in set(re.findall(r'data-ev="([\w-]+)"', html)):
            cited_by[i].add(f"{page_file(key)}")
    if "evidence" in cfg.pages:
        built["evidence"] = ("Evidence", P.page_evidence(cited_by))

    images_before = (
        len(list((ev.SITE_OUT / "img").glob("*")))
        if (ev.SITE_OUT / "img").exists()
        else 0
    )
    for key, (title, main) in built.items():
        (ev.SITE_OUT / page_file(key)).write_text(shell.wrap_page(key, title, main))
    images = (
        len(list((ev.SITE_OUT / "img").glob("*")))
        if (ev.SITE_OUT / "img").exists()
        else 0
    )
    total_words = {
        key: len(re.sub(r"<[^>]+>", " ", main).split())
        for key, (_, main) in built.items()
    }
    print(
        f"{len(built)} pages -> {ev.SITE_OUT}; {images} images ({images - images_before} new); claims cited: {len(P.USED)}"
    )
    print("words per page:", total_words)
    print(
        "totals:",
        {
            k: data["totals"][k]
            for k in (
                "claims_all",
                "patterns",
                "decisions",
                "handoffs",
                "dashed",
                "gaps",
                "people",
                "systems",
            )
        },
    )
    return 0


def page_file(key: str) -> str:
    """The file a page is written to (a journey page's own name comes from content.toml)."""
    flows = {f["key"]: f.get("page", f["key"] + ".html") for f in ev.flows()}
    return flows.get(key, key + ".html")
