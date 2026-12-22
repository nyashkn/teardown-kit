"""Self-test of the site check: break a copy of the built site one way at a time and require the check to fail each time.

Run after `site build`. Every defect is generated from what the site actually contains, so the same list works for any subject:
a stamp removed or swapped, a claim id that does not exist, a chip of another kind inside a group, a quote changed, a map number
without a panel entry, a dashed line drawn solid, a decision region or lens term that differs, a pick linked elsewhere, a count
bumped. A defect whose target page is not enabled is skipped, not counted as caught. Exit 1 when one goes unnoticed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
BUMP = lambda a, b: lambda m: f"{m.group(a)}{int(m.group(b)) + 1}"
STRIP_EV = lambda m: re.sub(r' data-ev="[^"]+"', "", m.group(0))


def _first(pat: str, text: str, flags=re.DOTALL):
    m = re.search(pat, text, flags)
    return m


def defects(raw: dict[str, str]) -> list[tuple[str, str, str, Any]]:
    """(what, page, pattern, replacement) built from the pages as they are."""
    out: list[tuple[str, str, str, Any]] = []
    all_html = "\n".join(raw.values())

    # stamps on figures: one defect per (origin, kind) pair the site shows
    seen = set()
    for m in re.finditer(
        r'<figure class="shot ([\w-]+)[^"]*"[^>]*><span class="stamp s-(\w+)"', all_html
    ):
        origin, kind = m.group(1), m.group(2)
        if origin in seen:
            continue
        seen.add(origin)
        page = next((n for n, t in raw.items() if f'class="shot {origin}' in t), None)
        if not page:
            continue
        out.append(
            (
                f"{origin} figure without its stamp",
                page,
                rf'(<figure class="shot {re.escape(origin)}[^"]*"[^>]*>)<span class="stamp s-{kind}"[^>]*>[^<]*</span>',
                r"\1",
            )
        )
        other = "tp" if kind != "tp" else "stated"
        out.append(
            (
                f"{origin} figure stamped as {other}",
                page,
                rf'(<figure class="shot {re.escape(origin)}[^"]*"[^>]*>)<span class="stamp s-{kind}"[^>]*>[^<]*</span>',
                rf'\1<span class="stamp s-{other}" data-kind="{other}">X</span>',
            )
        )

    # claim ids and chips
    ids = list(dict.fromkeys(re.findall(r'data-ev="([^"]+)"', all_html)))
    page_with_id = next(
        (n for n, t in raw.items() if "data-ev=" in t and n != "evidence.html"), None
    )
    if ids and page_with_id:
        out.append(
            (
                "cited claim id that is not in the evidence",
                page_with_id,
                r'data-ev="[^"]+"',
                'data-ev="zzzz-99"',
            )
        )
    tp_chip = _first(r'<a class="chip tp"[^>]*>3P ', all_html)
    if tp_chip:
        out.append(
            (
                "third-party claim chip without its 3P mark",
                next(n for n, t in raw.items() if tp_chip.group(0) in t),
                r'(<a class="chip tp"[^>]*>)3P ',
                r"\1",
            )
        )
    nonfirst = next(
        (
            m
            for m in re.finditer(r'<a class="chip ([\w-]+)"', all_html)
            if m.group(1) != "tp"
        ),
        None,
    )
    if nonfirst:
        out.append(
            (
                f"chip that says {nonfirst.group(1)} instead of its claim's origin",
                next(n for n, t in raw.items() if nonfirst.group(0) in t),
                rf'<a class="chip {nonfirst.group(1)}"',
                '<a class="chip"',
            )
        )
    tp_id = next(
        (
            i
            for i in ids
            if re.search(rf'class="chip tp"[^>]*data-ev="{re.escape(i)}"', all_html)
        ),
        None,
    )
    if tp_id:
        foreign = f' <a class="chip tp" href="evidence.html#ev-{tp_id}" data-ev="{tp_id}">3P {tp_id.rsplit("-", 1)[0][:4]}-{tp_id.rsplit("-", 1)[1]}</a>'
        for page, text in raw.items():
            stmt = _first(
                # stamp and chips only, stopping before the group's own close, so the foreign chip lands inside it
                r'<span class="cgroup" data-kind="stated">(?:<span class="stamp[^>]*>[^<]*</span>|<a [^>]*>[^<]*</a>| )*(?=</span>)',
                text,
            )
            if stmt:
                out.append(
                    (
                        "vendor chip group holding a third-party chip",
                        page,
                        re.escape(stmt.group(0)),
                        stmt.group(0) + foreign,
                    )
                )
                break

    # collisions
    cq = _first(
        r'<blockquote class="cq"[^>]*><p>\u201c', raw.get("collisions.html", "")
    )
    if cq:
        out.append(
            (
                "collision quote that is not in its claim",
                "collisions.html",
                r'(<blockquote class="cq"[^>]*><p>\u201c)\w+',
                r"\1Zzz",
            )
        )
        out.append(
            (
                "collision card without its OUR READ stamp",
                "collisions.html",
                r'(<article class="card collision det"[^>]*><header><span class="cid">C\d</span><h2>[^<]*</h2>)<span class="stamp s-read"[^>]*>OUR READ</span>',
                r"\1",
            )
        )
        out.append(
            (
                "collision source mix off by one",
                "collisions.html",
                r'(data-vendor=")(\d+)',
                BUMP(1, 2),
            )
        )
        out.append(
            (
                "collision third-party side without its stamp",
                "collisions.html",
                r'(<span class="cgroup" data-kind="tp">)<span class="stamp s-tp"[^>]*>[^<]*</span>',
                r"\1",
            )
        )

    # stages
    if "stages.html" in raw:
        out.append(
            (
                "stage claim count off by one",
                "stages.html",
                r'(data-claim-count=")(\d+)',
                BUMP(1, 2),
            )
        )
        heat = _first(
            r'(<td class="hc heat"[^>]*data-n=")([1-9]\d*)', raw["stages.html"]
        )
        if heat:
            out.append(
                (
                    "heatmap cell off by one",
                    "stages.html",
                    r'(<td class="hc heat"[^>]*data-n=")([1-9]\d*)',
                    BUMP(1, 2),
                )
            )

    # map
    if "map.html" in raw:
        mt = raw["map.html"]
        first_panel = _first(r'<article class="ho card k[A-Z]" id="ho-(\d+)"', mt)
        panel = _first(r'<article class="ho card k[A-Z]" id="ho-\d+"', mt)
        if first_panel and panel:
            out.append(
                (
                    "map panel entry whose number is not in the drawing",
                    "map.html",
                    re.escape(panel.group(0)),
                    panel.group(0).replace(
                        f'id="ho-{first_panel.group(1)}"', 'id="ho-999"'
                    ),
                )
            )
            out.append(
                (
                    "map panel entry without a claim chip",
                    "map.html",
                    re.escape(panel.group(0)) + r".*?</article>",
                    STRIP_EV,
                )
            )
        dashed = _first(r'<path class="map-ln k[A-Z] dsh" data-e="\d+"', mt)
        if dashed:
            out.append(
                (
                    "not-visible hand-off drawn solid",
                    "map.html",
                    re.escape(dashed.group(0)),
                    dashed.group(0).replace(" dsh", ""),
                )
            )
        read = _first(
            r'(<article class="ho card k[A-Z]" id="ho-\d+"[^>]*>.*?)<p class="holine"><span class="cgroup" data-kind="read">.*?</span></p>',
            mt,
        )
        if read:
            out.append(
                (
                    "read hand-off without its OUR READ group",
                    "map.html",
                    re.escape(read.group(1))
                    + r'<p class="holine"><span class="cgroup" data-kind="read">.*?</span></p>',
                    read.group(1),
                )
            )

    # decisions
    if "decisions.html" in raw:
        dt = raw["decisions.html"]
        d1 = _first(r'<article class="det card" id="(D\d+)"', dt)
        if d1:
            out.append(
                (
                    "decision whose screen is not its picture",
                    "decisions.html",
                    rf'(<article class="det card" id="{d1.group(1)}"[^>]*>.*?<figure class="shot [^"]*" data-origin="[^"]*" data-file=")[^"]+',
                    r"\1sl-nonexistent-picture",
                )
            )
            out.append(
                (
                    "decision region that differs from the pack",
                    "decisions.html",
                    r'(<article class="det card" id="'
                    + d1.group(1)
                    + r'"[^>]*>.*?data-box=")[\d.]+',
                    r"\g<1>1",
                )
            )
        row = _first(r'<a class="row" href="#(D\d+)"', dt)
        if row:
            out.append(
                (
                    "decision row without its detail",
                    "decisions.html",
                    rf'<a class="row" href="#{row.group(1)}"',
                    f'<a class="row" href="#{row.group(1)}x"',
                )
            )
        term = _first(r'data-term="([^"]+)"', dt)
        if term and term.group(1) != "new":
            out.append(
                (
                    "decision with a lens term that is not in the lens files",
                    "decisions.html",
                    rf'data-term="{re.escape(term.group(1))}"',
                    'data-term="zzz-not-a-term"',
                )
            )
        if _first(
            r'<dd data-basis="OUR READ">.*?<span class="cgroup" data-kind="read">', dt
        ):
            out.append(
                (
                    "decision reason without its OUR READ stamp",
                    "decisions.html",
                    r'(<dd data-basis="OUR READ">.*?)<span class="cgroup" data-kind="read">.*?</span>',
                    r"\1",
                )
            )

    # patterns
    if "patterns.html" in raw:
        p = _first(r'<a class="row" id="(r-P\d+)".*?</a>', raw["patterns.html"])
        if p:
            out.append(
                ("pattern row missing", "patterns.html", re.escape(p.group(0)), "")
            )

    # picks and gallery
    if "gallery.html" in raw and _first(r'data-pick="[0-9a-f]+"', raw["gallery.html"]):
        yt = _first(
            r'(<a class="watch" href="https://www\.youtube\.com/watch\?v=)[\w-]{11}',
            raw["gallery.html"],
        )
        if yt:
            out.append(
                (
                    "picked moment linked to another video",
                    "gallery.html",
                    r'(<a class="watch" href="https://www\.youtube\.com/watch\?v=)[\w-]{11}',
                    r"\1AAAAAAAAAAA",
                )
            )

    # evidence
    if "evidence.html" in raw and _first(
        r'<li id="ev-[^"]+" class="ev ', raw["evidence.html"]
    ):
        out.append(
            (
                "evidence item missing",
                "evidence.html",
                r'<li id="ev-[^"]+" class="ev .*?</li>',
                "",
            )
        )

    # method and generic page rules
    if "method.html" in raw and _first(
        r'data-stage="clips" data-n="\d+"', raw["method.html"]
    ):
        out.append(
            (
                "method funnel count off by one",
                "method.html",
                r'(data-stage="clips" data-n=")(\d+)',
                BUMP(1, 2),
            )
        )
    h1_page = next((n for n, t in raw.items() if "<h1" in t), None)
    if h1_page:
        out.append(("page without a title heading", h1_page, r"<h1>.*?</h1>", ""))
    anchor = _first(r'href="([\w-]+\.html)#([\w-]+)"', all_html)
    if anchor:
        out.append(
            (
                "anchor that does not resolve",
                next(n for n, t in raw.items() if anchor.group(0) in t),
                re.escape(anchor.group(0)),
                f'href="{anchor.group(1)}#zz-nope"',
            )
        )
    img = _first(r'src="img/[^"]+"', all_html)
    if img:
        out.append(
            (
                "image that does not exist",
                next(n for n, t in raw.items() if img.group(0) in t),
                r'src="img/[^"]+"',
                'src="img/missing.jpg"',
            )
        )
    return out


def _run_check(subject: Path, site_dir: Path | None, out: Path) -> tuple[int, str]:
    cmd = [
        sys.executable,
        "-m",
        "teardown_kit.cli",
        "site",
        "check",
        "--subject",
        str(subject),
        "--out",
        str(out),
    ]
    if site_dir:
        cmd += ["--site-dir", str(site_dir)]
    env = {"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    r = subprocess.run(
        cmd, capture_output=True, text=True, env=env, cwd=str(subject), check=False
    )
    return r.returncode, (r.stdout + r.stderr).strip().splitlines()[-1][:150] if (
        r.stdout + r.stderr
    ).strip() else ""


def selftest(
    subject: Path, site_dir: Path | None = None, out: Path | None = None
) -> int:
    from .config import Config

    cfg = Config.load(Path(subject), site_dir)
    site = (out or cfg.out / "site").resolve()
    code, last = _run_check(cfg.subject_dir, site_dir, site)
    assert code == 0, f"the real site must pass first: {last}"
    raw = {p.name: p.read_text() for p in sorted(site.glob("*.html"))}
    cases = defects(raw)
    missed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for what, page, pat, repl in cases:
            copy = Path(tmp) / "site"
            shutil.rmtree(copy, ignore_errors=True)
            shutil.copytree(site, copy, ignore=shutil.ignore_patterns("img"))
            if (site / "img").exists():
                (copy / "img").symlink_to(site / "img")
            text = (copy / page).read_text()
            broken, n = re.subn(pat, repl, text, count=1, flags=re.DOTALL)
            if not n:
                print(
                    f"SKIP  {what}: the pattern no longer matches {page}; update selftest.py"
                )
                continue
            (copy / page).write_text(broken)
            code, last = _run_check(cfg.subject_dir, site_dir, copy)
            missed += code == 0
            print(f"{'caught' if code else 'MISSED'}  {what}\n        {last}")
    print(f"{len(cases) - missed} of {len(cases)} defects caught")
    return 1 if missed else 0
