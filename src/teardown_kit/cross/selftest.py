"""Prove the cross-site check can fail: copy the built pages, break one thing at a time, and require the check to report the expected category.

Every defect is generated from what the pages actually contain (a first stamp, a first evidence row, a first backlog row ...), so the same list
works for any portfolio. A defect whose target is not on the pages (no pictures, no whitespace cards) is not generated; a generated defect
that no longer matches its page is a bug in this file and fails the run, so the gate cannot shrink unnoticed.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.check import Checker

SWAP_KIND = {"stated": "tp", "tp": "stated", "mockup": "tp", "read": "stated"}
SWAP_CONV = {
    "converged": "mixed",
    "mixed": "converged",
    "split": "single",
    "single": "split",
    "none": "single",
}
# defects only the parity gate can see (the page's static part is untouched): with --skip-parity they are not run, and the run says so
NEEDS_ENGINE = {"the Re-weight engine changed"}
BUMP = lambda a, b, by=3: lambda m: f"{m.group(a)}{float(m.group(b)) + by:g}"


def defects(
    raw: dict[str, str], an: Analysis | None = None
) -> list[tuple[str, str, str, object, str]]:
    """(what, page, pattern, replacement, expected category), built from the pages as they are."""
    out: list[tuple[str, str, str, object, str]] = []

    def add(what, page, pat, rep, cat):
        if page in raw and re.search(pat, raw[page], re.DOTALL):
            out.append((what, page, pat, rep, cat))

    first = lambda page, pat: re.search(pat, raw.get(page, ""), re.DOTALL)
    # stamps
    m = first("grid", r'<span class="stamp s-(\w+)" data-kind="\1">([^<]+)</span>')
    if m:
        add(
            "a stamp word changed",
            "grid",
            rf'(<span class="stamp s-{m[1]}" data-kind="{m[1]}">){re.escape(m[2])}',
            r"\1STAMPED",
            "stamp",
        )
    add(
        "a stamp removed from a picture frame",
        "grid",
        r'(<span class="crop[^"]*"[^>]*data-stamp="(\w+)"[^>]*><img[^>]*>(?:<i class="bx"[^>]*></i>)?)<span class="stamp s-\2"[^>]*>[^<]*</span>',
        r"\1",
        "stamp",
    )
    m = first("jobs", r'<li class="ev"[^>]*data-stamp="(\w+)"')
    if m:
        add(
            "an evidence row stamped as another origin",
            "jobs",
            r'(<li class="ev"[^>]*data-stamp=")\w+(")',
            rf"\g<1>{SWAP_KIND[m[1]]}\2",
            "stamp",
        )
    m = first("grid", r'<div class="cell" data-p="\w+"[^>]*data-stamp="(\w+)"')
    if m:
        add(
            "a grid cell restamped",
            "grid",
            r'(<div class="cell" data-p="\w+"[^>]*data-stamp=")\w+(")',
            rf"\g<1>{SWAP_KIND[m[1]]}\2",
            "stamp",
        )
    # evidence
    add(
        "a quote edited",
        "jobs",
        r'(<li class="ev"[^>]*data-k="claim"[^>]*>.*?<q>)(.)',
        r"\1§",
        "evidence",
    )
    add(
        "an evidence claim id that does not exist",
        "jobs",
        r'(data-k="claim" data-p="[\w-]+" data-r=")[^"]+"',
        r'\1zzzz-99"',
        "evidence",
    )
    add("an evidence row removed", "jobs", r'<li class="ev".*?</li>', "", "evidence")
    # grid
    add(
        "a decision id that does not exist",
        "grid",
        r'(<div class="cell" data-p="[\w-]+" data-dec=")([^" ]+)',
        r"\1\2zz",
        "grid",
    )
    m = first(
        "grid",
        r'<td class="cv-col" data-label="Convergence"><span class="cv cv-(\w+)">\1</span>',
    )
    if m:
        add(
            "a convergence label swapped",
            "grid",
            r'(<td class="cv-col" data-label="Convergence"><span class="cv cv-)(\w+)(">)\2(</span>)',
            lambda x: f"{x[1]}{SWAP_CONV[x[2]]}{x[3]}{SWAP_CONV[x[2]]}{x[4]}",
            "grid",
        )
    add("a decision in no grid cell", "grid", r'<div class="cell".*?</div>', "", "grid")
    add(
        "a type value changed",
        "grid",
        r"(value = J x E x C = [\d.]+ x \d x [\d.]+ = )([\d.]+)( \(rank)",
        lambda x: f"{x[1]}{float(x[2]) + 1:g}{x[3]}",
        "score",
    )
    add(
        "a crop box that is not the decision's",
        "grid",
        r'(<span class="crop [^"]*"[^>]*data-box=")[\d.,]+"',
        r'\g<1>1,1,1,1"',
        "picture",
    )
    add(
        "a picture frame without a label",
        "grid",
        r'(<span class="crop [^"]*" role="img") aria-label="[^"]*"',
        r"\1",
        "a11y",
    )
    add(
        "a picture that is not there",
        "grid",
        r'<img src="img/[\w.-]+"',
        '<img src="img/nope.jpg"',
        "anchor",
    )
    # jobs
    add(
        "a job J changed",
        "jobs",
        r'(<tr data-row data-open="det-[^"]+"[^>]*data-j=")([\d.]+)"',
        lambda x: f'{x[1]}{float(x[2]) + 0.5:g}"',
        "score",
    )
    # backlog
    add(
        "a value changed",
        "backlog",
        r"(value = J x E x C = [\d.]+ x \d x [\d.]+ = )([\d.]+)",
        BUMP(1, 2),
        "score",
    )
    add(
        "a priority changed",
        "backlog",
        r'(<tr data-row data-open="det-[^"]+" data-pri=")(\d)"',
        lambda x: f'{x[1]}{3 if x[2] != "3" else 1}"',
        "score",
    )
    add(
        "an E part flipped",
        "backlog",
        r'<span class="tag">\+1 any source</span>',
        '<span class="tag off">+0 any source</span>',
        "score",
    )
    add(
        "the rank order broken",
        "backlog",
        r'(data-open="det-[^"]+"[^>]*data-order=")1"',
        rf'\g<1>{(len(an.model()["backlog"]) if an else 9) + 3}"',
        "score",
    )
    add(
        "a claim id of a source pattern that does not exist",
        "backlog",
        r'(data-claims=")([^" ]+)',
        r"\1zz-99",
        "backlog",
    )
    add(
        "a source pattern in no row",
        "backlog",
        r'<li data-pat="[^"]+" data-claims=.*?</li>',
        "",
        "backlog",
    )
    add(
        "a derived mark removed",
        "backlog",
        r'<span class="tag">derived from the briefs</span>',
        "",
        "backlog",
    )
    ids = re.findall(
        r'<tr data-row data-open="det-([^"]+)" data-pri', raw.get("backlog", "")
    )
    if ids:
        add(
            "a backlog row deleted",
            "backlog",
            rf'<tr data-row data-open="det-{re.escape(ids[-1])}" data-pri.*?</tr>',
            "",
            "count",
        )
    # whitespace
    cards = re.findall(
        r'<article class="card wcard" id="([^"]+)" data-w="([^"]+)"',
        raw.get("whitespace", ""),
    )
    if len(cards) >= 2:
        add(
            "a repeated id",
            "whitespace",
            rf'id="{re.escape(cards[1][0])}" data-w="{re.escape(cards[1][1])}"',
            f'id="{cards[0][0]}" data-w="{cards[1][1]}"',
            "structure",
        )
    add("a render accident", "whitespace", r"(<b>Risk\.</b> )", r"\1NaN ", "hygiene")
    # structure and anchors
    add(
        "an external script",
        "jobs",
        r"</body>",
        '<script src="https://example.com/x.js"></script></body>',
        "structure",
    )
    add(
        "a broken anchor",
        "index",
        r'href="(backlog|jobs|grid)\.html#det-[^"]+"',
        r'href="\1.html#det-ZZ99"',
        "anchor",
    )
    add(
        "the Re-weight tab removed",
        "index",
        r'<a href="weights.html">Re-weight</a>',
        "",
        "structure",
    )
    # counts and hygiene
    add(
        "an overview number",
        "index",
        r"(<div><span>Backlog rows \(source patterns\)</span><b>)(\d+)",
        BUMP(1, 2, 1),
        "count",
    )
    add(
        "the headline count changed",
        "index",
        r"(First: )(\d+)( of )",
        lambda x: f"{x[1]}{int(x[2]) + 3}{x[3]}",
        "count",
    )
    add(
        "a banned word",
        "method",
        r"(Nothing is ranked by hand\.)",
        r"\1 A seamless view of it.",
        "hygiene",
    )
    # money and playbooks (only where the portfolio has them)
    add("a money quote edited", "money", r"(<q>)(.)", r"\1§", "money")
    add(
        "a playbook removed from the comparison",
        "playbooks",
        r'<tr data-pb="[^"]+">.*?</tr>',
        "",
        "money",
    )
    # the Re-weight page
    add(
        "a Re-weight control removed",
        "weights",
        r'<input type="range"[^>]*data-ctl="job\.pain_share"[^>]*><input type="number"[^>]*data-ctl="job\.pain_share"[^>]*>',
        "",
        "weights",
    )
    add(
        "a Re-weight default changed",
        "weights",
        r'(id="c-job-pain-share"[^>]*value=")([\d.]+)"',
        lambda x: f'{x[1]}{0.7 if float(x[2]) != 0.7 else 0.3}"',
        "weights",
    )
    add(
        "the Re-weight data changed",
        "weights",
        r'(window\.RWDATA=\{"products": \[")([^"]+)(", ")([^"]+)(")',
        r"\1\4\3\2\5",
        "weights",
    )
    add(
        "the Re-weight engine changed",
        "weights",
        r"Number\(\(x \+ 1e-9\)\.toFixed\(2\)\)",
        "Number(x.toFixed(2))",
        "weights",
    )
    add(
        "a preset removed",
        "weights",
        r'<button class="preset"[^>]*data-preset="[^"]+"[^>]*>[^<]*</button>(?!.*<button class="preset")',
        "",
        "weights",
    )
    add(
        "the Re-weight table changed",
        "weights",
        r'(<tr id="x-[^"]+"[^>]*data-value=")([\d.]+)"',
        lambda x: f'{x[1]}{float(x[2]) + 3:g}"',
        "weights",
    )
    return out


def selftest(an: Analysis, site_dir: Path | None = None, js: str = "require") -> int:
    site = Path(site_dir) if site_dir else an.p.site
    cache: dict[bytes, object] = {}
    base = Checker(an, site, js, parse_cache=cache)
    problems = base.run()
    if problems:
        print(
            f"the pristine site fails the check ({len(problems)} problems); fix that first:"
        )
        print("\n".join(f"  {p}" for p in problems[:8]))
        return 1
    raw = {f.stem: f.read_text() for f in sorted(site.glob("*.html"))}
    cases = defects(raw, an)
    missed, stale, skipped = [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "site"
        copy.mkdir()
        if (site / "img").exists():
            (copy / "img").symlink_to((site / "img").resolve())
        for what, page, pat, rep, cat in cases:
            if js == "skip" and what in NEEDS_ENGINE:
                skipped.append(what)
                print(f"skipped [{cat}] {what}: only the parity gate sees it")
                continue
            for n, h in raw.items():
                (copy / f"{n}.html").write_text(h)
            broken, n_ = re.subn(pat, rep, raw[page], count=1, flags=re.DOTALL)  # type: ignore[arg-type]
            if not n_:
                stale.append(what)
                print(
                    f"STALE   {what}: its pattern no longer matches {page}.html; update selftest.py"
                )
                continue
            (copy / f"{page}.html").write_text(broken)
            found = Checker(an, copy, js, parse_cache=cache).run()
            hit = [p for p in found if f"[{cat}]" in p]
            if not hit:
                missed.append(what)
            print(
                f"{'caught' if hit else 'MISSED'}  [{cat}] {what}"
                + (
                    ""
                    if hit
                    else f"\n        got: {found[0][:140] if found else 'no problem at all'}"
                )
            )
        shutil.rmtree(copy, ignore_errors=True)
    for note in base.notes:
        print(f"note: {note}")
    caught = len(cases) - len(missed) - len(stale) - len(skipped)
    print(
        f"{caught} of {len(cases)} defects caught"
        + (f"; {len(skipped)} need the parity gate (not run)" if skipped else "")
    )
    return 1 if missed or stale else 0
