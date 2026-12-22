"""`money.html` (a product list beside one product at a time: summary, how it charges, money flow, facts, levers, gaps; and a
side-by-side overview) and `playbooks.html`, from the checked money files.
The pages are a pure function of the files, so `cross check` can require the built ones to equal what this writes now.
"""

from __future__ import annotations

import re
import textwrap
from types import SimpleNamespace

from teardown_kit.cross import money as mn
from teardown_kit.cross.portfolio import Portfolio, PortfolioError
from teardown_kit.cross.shell import head, nav_for, page_shell
from teardown_kit.site import stamp as st
from teardown_kit.site.base import esc, pl

LINE = 15  # px between the diagram's text lines
BOX_W, CO_X, CO_W, RIGHT_X = 164, 388, 184, 792  # on a 960-wide drawing


class MoneyError(PortfolioError):
    def __init__(self, problems: list[str]):
        super().__init__(
            "the money files have problems; nothing was written:\n  "
            + "\n  ".join(problems)
        )
        self.problems = problems


# ------------------------------------------------------------------ the diagram
def _wrap(s: str, width: int, lines: int) -> list[str]:
    out = textwrap.wrap(s, width) or [""]
    if len(out) > lines:  # the flow table under the drawing has the whole sentence
        out = out[:lines]
        out[-1] = out[-1][: width - 1] + "…"
    return out


def _lane(n: int, f: mn.Flow, width: int) -> tuple[list[str], list[str], int]:
    above = _wrap(f"{n}. {f.amount or 'amount not public'}", width, 3)
    below = _wrap(f.what, width, 3) + (["(our read)"] if f.basis == "read" else [])
    return above, below, max(54, LINE * (len(above) + len(below)) + 18)


def _text(x: float, y: float, s: str, cls: str = "") -> str:
    c = f' class="{cls}"' if cls else ""
    return f'<text x="{x:g}" y="{y:g}" text-anchor="middle"{c}>{esc(s)}</text>'


def _box(x: int, y: int, h: int, name: str, role: str) -> str:
    lines = _wrap(name, 24, max(2, (h - 20) // LINE - 1))
    ty = y + h / 2 - (len(lines) + bool(role)) * LINE / 2 + 11
    out = f'<rect x="{x}" y="{y + 3}" width="{BOX_W}" height="{h - 6}" rx="6"/>'
    out += "".join(_text(x + BOX_W / 2, ty + i * LINE, t) for i, t in enumerate(lines))
    return out + _text(x + BOX_W / 2, ty + len(lines) * LINE, role, "role")


def _arrow(key: str, f: mn.Flow, lane, x1: int, x2: int, top: int) -> str:
    above, below, h = lane
    y = top + (h - LINE * (len(above) + len(below)) - 8) // 2 + LINE * len(above) + 4
    mid = (x1 + x2) / 2
    read = f.basis == "read"
    out = f'<line class="fa{" read" if read else ""}" x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" marker-end="url(#mf-{key}-{f.basis})"/>'
    out += "".join(
        _text(mid, y - 6 - (len(above) - 1 - i) * LINE, t, "amt")
        for i, t in enumerate(above)
    )
    return out + "".join(
        _text(mid, y + 15 + i * LINE, t, "rd" if read else "")
        for i, t in enumerate(below)
    )


def diagram(sm: mn.SubjectMoney, company: str) -> str:
    """Who pays whom: money in on the left of the company, what it gives or pays on the right, flows between others below."""
    m, key = sm.money, sm.folder
    party = {x.id: x for x in m.party}
    numbered = list(enumerate(m.flow, 1))
    body: list[str] = []
    heights = []
    for side, box_x, x1, x2 in (
        ("src", 4, 4 + BOX_W, CO_X),
        ("to", RIGHT_X, CO_X + CO_W, RIGHT_X),
    ):
        here = "to" if side == "src" else "src"
        groups: dict[str, list] = {}
        for n, f in numbered:
            if getattr(f, here) == "company":
                groups.setdefault(getattr(f, side), []).append((n, f))
        y = 0
        for pid, flows in groups.items():
            top = y
            for n, f in flows:
                lane = _lane(n, f, 32)
                body.append(_arrow(key, f, lane, x1, x2, y))
                y += lane[2]
            body.append(_box(box_x, top, y - top, party[pid].name, party[pid].role))
        heights.append(y)
    main = max(*heights, 60)
    co = _wrap(company, 22, 3)
    body.append(
        f'<rect class="co" x="{CO_X}" y="3" width="{CO_W}" height="{main - 6}" rx="8"/>'
    )
    body += [
        _text(
            CO_X + CO_W / 2,
            min(main / 2 - len(co) * LINE / 2, 20) + 11 + i * LINE,
            t,
            "amt",
        )
        for i, t in enumerate(co)
    ]
    y = main
    for n, f in numbered:
        if "company" in (f.src, f.to):
            continue
        lane = _lane(n, f, 72)
        for pid, x in ((f.src, 4), (f.to, RIGHT_X)):
            body.append(_box(x, y, lane[2], party[pid].name, party[pid].role))
        body.append(_arrow(key, f, lane, 4 + BOX_W, RIGHT_X, y))
        y += lane[2]
    marks = "".join(
        f'<marker id="mf-{key}-{b}" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="10" markerHeight="10" markerUnits="userSpaceOnUse" orient="auto"><path class="ah {b}" d="M0 0L10 5L0 10z"/></marker>'
        for b in ("stated", "read")
    )
    return (
        f'<div class="flow"><svg viewBox="0 0 960 {y}" role="img" aria-label="{esc(company)}: {pl(len(m.flow), "money flow")}, listed in the table below">'
        f"<defs>{marks}</defs>{''.join(body)}</svg></div>"
        '<p class="small muted">Solid arrow: a source says it. Dashed arrow with a hollow head: our read. An arrow carries money, or free service or data where its label says so.</p>'
    )


# ------------------------------------------------------------------ money.html
def evidence(sm: mn.SubjectMoney, ids: list[str]) -> str:
    lis = []
    for i in dict.fromkeys(ids):
        c = sm.claims[i]
        kind = "tp" if c.independent else "stated"
        cls = "chip tp" if c.independent else "chip"
        url = c.claim.source_url
        link = (
            f'<a class="{cls}" href="{esc(url)}" target="_blank" rel="noopener">{esc(i)}</a>'
            if url.startswith("http")
            else f'<span class="{cls}" title="{esc(url)}">{esc(i)}</span>'
        )
        lis.append(
            f'<li class="ev" data-stamp="{kind}"><div class="evh">{st.stamp(kind)} {link}</div><q>{esc(c.claim.quote)}</q></li>'
        )
    return f'<details class="more"><summary>{pl(len(lis), "claim")}</summary><ul class="evl">{"".join(lis)}</ul></details>'


def _table(heads: list[str], rows: list[list[str]]) -> str:
    ths = "".join(f"<th>{h}</th>" for h in heads)
    trs = "".join(
        "<tr>"
        + "".join(f'<td data-label="{h}">{v}</td>' for h, v in zip(heads, r))
        + "</tr>"
        for r in rows
    )
    return f'<div class="pane"><table class="t stack compact"><thead><tr>{ths}</tr></thead><tbody>{trs}</tbody></table></div>'


def _calc(x) -> str:
    return (
        f'<br><span class="small muted">{st.stamp("read")} computed: {esc(x.calc)}</span>'
        if x.calc
        else ""
    )


def _lever(sm: mn.SubjectMoney, v: mn.Lever, place: str) -> str:
    steps = "".join(f"<li>{esc(s)}</li>" for s in v.steps)
    level = sm.strength(v)
    result = (
        f"<p><b>Result.</b> {esc(v.outcome)}</p>{evidence(sm, v.outcome_claims)}"
        if v.outcome
        else ""
    )
    return (
        f'<details class="card lever" id="lv-{sm.folder}-{v.id}"><summary><h4>{esc(v.name)}</h4> <span class="tag">{v.stage}</span> '
        f'<span class="tag{"" if level else " off"}">{mn.STRENGTH[level]}</span></summary>{place}'
        f"<ol>{steps}</ol><p><b>Needs.</b> {esc(v.needs)}</p><p class='small'><b>Shows they do it.</b></p>{evidence(sm, v.claims)}{result}</details>"
    )


# ------------------------------------------------------------------ how a product charges, read from its flows and price facts
NOT_STATED = '<span class="muted">not stated</span>'
PERIODS = (
    ("monthly", re.compile(r"a month|per month|/month|monthly", re.IGNORECASE)),
    ("yearly", re.compile(r"a year|per year|/year|\byearly\b|\bannual", re.IGNORECASE)),
    ("one-off", re.compile(r"one-off|up[- ]?front", re.IGNORECASE)),
    ("in instalments", re.compile(r"\d+x |instal?ment", re.IGNORECASE)),
    (
        "per use",
        re.compile(r"(per|a) (class|session|paper|pack|manuscript)\b", re.IGNORECASE),
    ),
)
FREE = re.compile(
    r"\bfree\b|\btrial\b|no charge|no licen[cs]e fee|\$0\b|₹0", re.IGNORECASE
)
SECTIONS = {
    "summary": "Summary",
    "charge": "How they charge",
    "flow": "Money flow",
    "facts": "Money facts",
    "levers": "Growth levers",
    "gaps": "Gaps",
}


def _names(m: mn.Money, company: str) -> dict[str, str]:
    return {x.id: x.name for x in m.party} | {"company": company}


def charges(m: mn.Money) -> list[mn.Flow]:
    """Flows into the company from those who buy it, and from users where an amount is named (their other flows are data or referrals)."""
    role = {x.id: x.role for x in m.party}
    return [
        f
        for f in m.flow
        if f.to == "company"
        and (role.get(f.src) == "payer" or (role.get(f.src) == "user" and f.amount))
    ]


def free_offers(m: mn.Money) -> list[mn.Flow]:
    role = {x.id: x.role for x in m.party}
    return [
        f
        for f in m.flow
        if f.src == "company"
        and role.get(f.to) in ("payer", "user")
        and FREE.search(f"{f.what} {f.amount}")
    ]


def headline(m: mn.Money, company: str) -> list[tuple[str, str]]:
    """(who pays, their first amount with a figure in it, or '') in the money file's order."""
    who, out = _names(m, company), {}
    for f in charges(m):
        if not out.get(f.src):
            out[f.src] = f.amount if re.search(r"\d", f.amount) else ""
    return [(who[k], v) for k, v in out.items()]


def _prices(rows: list[tuple[str, str]]) -> str:
    if not rows:
        return '<span class="muted">no paying customer recorded</span>'
    return f'<ul class="pays">{"".join(map(_payer, rows))}</ul>'


def _payer(row: tuple[str, str]) -> str:
    who, amount = row
    return f"<li><b>{esc(who)}</b> {esc(amount) or '<span class=muted>price not public</span>'}</li>"


def _billed(f: mn.Flow) -> str:
    got = [name for name, rx in PERIODS if rx.search(f"{f.amount} {f.what}")]
    return ", ".join(got) or NOT_STATED


def _amount(f: mn.Flow, missing: str = "no public amount") -> str:
    shown = esc(f.amount) or f'<span class="muted">{missing}</span>'
    read = f" {st.stamp('read')}" if f.basis == "read" else ""
    return shown + read + _calc(f)


def _facts(sm: mn.SubjectMoney, facts: list[mn.Fact], price: bool) -> str:
    rows = [
        ([] if price else [f.kind])
        + [
            esc(f.when) or '<span class="muted">undated</span>',
            esc(f.value) + _calc(f),
            esc(f.text),
            evidence(sm, f.claims),
        ]
        for f in facts
    ]
    heads = (["When", "Price"] if price else ["Kind", "When", "Value"]) + [
        "Fact",
        "Evidence",
    ]
    return _table(heads, rows)


def _charge(sm: mn.SubjectMoney, company: str) -> str:
    m = sm.money
    who = _names(m, company)
    paid = [
        [
            esc(who[f.src]),
            esc(f.what),
            _amount(f, "price not public"),
            _billed(f),
            evidence(sm, f.claims),
        ]
        for f in charges(m)
    ]
    free = [
        [esc(who[f.to]), esc(f.what), _amount(f, "no charge"), evidence(sm, f.claims)]
        for f in free_offers(m)
    ]
    prices = [f for f in m.fact if f.kind == "price"]
    return (
        '<p class="small muted">Money from those who buy or use it; funding and partner money are under Money flow. "Billed" is read off the wording.</p>'
        "<h4>Who pays, for what</h4>"
        + (
            _table(["Who pays", "For what", "Amount", "Billed", "Evidence"], paid)
            if paid
            else '<p class="muted">No paying customer recorded; no public price.</p>'
        )
        + "<h4>Free tier or trial</h4>"
        + (
            _table(["Who gets it", "What", "Terms", "Evidence"], free)
            if free
            else '<p class="muted">Nothing recorded.</p>'
        )
        + "<h4>Prices on record</h4>"
        + (
            _facts(sm, prices, True)
            if prices
            else '<p class="muted">No public price recorded.</p>'
        )
    )


def _first_sentence(s: str) -> str:
    return re.split(r"(?<=\.)\s+(?=[A-Z])", s, maxsplit=1)[0]


def _subject(sm: mn.SubjectMoney, name: str, places: dict[str, str]) -> str:
    key = f"m-{sm.folder}"
    opening = (
        f'<section class="view money" id="{key}" data-name="{esc(name)}" tabindex="-1">'
    )
    m = sm.money
    if m is None:
        return f'{opening}<div class="phead"><h2>{esc(name)}</h2></div><p class="muted">No <code>money/money.toml</code> yet: a gap in this comparison, not a finding about the product.</p></section>'
    who = _names(m, name)
    flows = [
        [
            str(n),
            f"{esc(who[f.src])} → {esc(who[f.to])}",
            esc(f.what),
            (esc(f.amount) or '<span class="muted">not public</span>') + _calc(f),
            st.stamp("read") if f.basis == "read" else "a source says it",
            evidence(sm, f.claims),
        ]
        for n, f in enumerate(m.flow, 1)
    ]
    facts = [f for f in m.fact if f.kind != "price"]
    body = {
        "summary": f"<p class='lead'>{st.stamp('read')} {esc(m.summary)}</p><h4>Who pays, and the headline price</h4>{_prices(headline(m, name))}"
        f'<p><a href="#{key}-charge">Every charge, free offer and price on record</a></p>',
        "charge": _charge(sm, name),
        "flow": diagram(sm, name)
        + _table(["#", "From and to", "What", "Amount", "Basis", "Evidence"], flows)
        if flows
        else '<p class="muted">No money flow recorded.</p>',
        "facts": _facts(sm, facts, False)
        if facts
        else '<p class="muted">No money fact recorded beyond prices.</p>',
        "levers": "".join(
            _lever(sm, v, places.get(f"{sm.folder}:{v.id}", "")) for v in m.lever
        )
        or '<p class="muted">No growth lever recorded.</p>',
        "gaps": f"<ul>{''.join(f'<li>{esc(g.what)} <span class=muted>(searched: {esc(g.tried)})</span></li>' for g in m.gap)}</ul>"
        if m.gap
        else '<p class="muted">No gap recorded.</p>',
    }
    count = {
        "flow": len(m.flow),
        "facts": len(facts),
        "levers": len(m.lever),
        "gaps": len(m.gap),
    }
    nav = "".join(
        f'<a href="#{key}-{k}">{t}{f" <span>{count[k]}</span>" if k in count else ""}</a>'
        for k, t in SECTIONS.items()
    )
    head_ = (
        f'<div class="phead"><h2>{esc(name)}</h2><p>{esc(_first_sentence(m.summary))}</p>'
        f'<nav class="secnav" aria-label="{esc(name)}: sections">{nav}</nav></div>'
    )
    secs = "".join(
        f'<section class="sec" id="{key}-{k}"><h3>{t}</h3>{body[k]}</section>'
        for k, t in SECTIONS.items()
    )
    return f"{opening}{head_}{secs}</section>"


def _overview(pairs: list[tuple[mn.SubjectMoney, str]]) -> str:
    rows = []
    for sm, name in pairs:
        link = f'<a class="rowlink" href="#m-{sm.folder}">{esc(name)}</a>'
        m = sm.money
        if m is None:
            rows.append([link] + ['<span class="muted">no money file yet</span>'] * 3)
            continue
        free = "".join(f"<li>{esc(f.what)}</li>" for f in free_offers(m))
        rows.append(
            [
                link,
                _prices(headline(m, name)),
                f'<ul class="pays">{free}</ul>'
                if free
                else '<span class="muted">none recorded</span>',
                esc(_first_sentence(m.summary)),
            ]
        )
    return _table(
        [
            "Product",
            "Who pays, and the headline price",
            "Free tier or trial",
            "Model (our read)",
        ],
        rows,
    )


def _side(pairs: list[tuple[mn.SubjectMoney, str]]) -> str:
    items = []
    for sm, name in pairs:
        line, find = "No money file yet.", name
        if sm.money:
            line = _first_sentence(sm.money.summary)
            find = f"{name} {sm.money.summary} {' '.join(x.name for x in sm.money.party)}"  # fmt: skip
        items.append(
            f'<li data-find="{esc(find.lower())}"><a href="#m-{sm.folder}"><b>{esc(name)}</b><span>{esc(line)}</span></a></li>'
        )
    return (
        '<aside class="mside" id="mside" aria-label="Products">'
        '<input type="search" id="mq" placeholder="Filter products" aria-label="Filter products" autocomplete="off">'
        f'<nav aria-label="Products"><a class="all" href="#overview">All products compared</a><ul>{"".join(items)}</ul></nav>'
        '<p class="small muted" id="mnone" role="status" hidden>No product matches.</p></aside>'
    )


def money_page(p: Portfolio, nav: dict, r: mn.Report) -> str:
    places: dict[str, str] = {}
    if "playbooks" in nav and r.playbooks:
        for pb in r.playbooks.playbook:
            for ref in pb.seen:
                places[ref] = (
                    f'<p class="small">Playbook <a class="chip" href="playbooks.html#{pb.id}">{pb.id}</a> {esc(pb.name)}</p>'
                )
        for u in r.playbooks.unused:
            places[u.lever] = f'<p class="small muted">In no playbook: {esc(u.why)}</p>'
    pairs = [(sm, s.name) for sm, s in zip(r.subjects, p.subjects, strict=True)]
    lede = f"How the {p.count_word} products make money, from their teardowns' claims. Every summary is OUR READ; open a claim count for the quote and its source."
    main = (
        f'<div class="mapp">{_side(pairs)}<div class="mmain">'
        '<div class="mbar"><button class="btn" id="mpick" type="button" aria-controls="mside" aria-expanded="false">Products</button><span id="mwhere"></span></div>'
        f'<div class="views"><section class="view" id="overview" tabindex="-1">{head("How each product makes money", esc(lede), read=False)}{_overview(pairs)}</section>'
        + "".join(_subject(sm, n, places) for sm, n in pairs)
        + '</div></div></div><div class="mscrim" id="mscrim"></div>'
    )
    return page_shell(p, nav, "money", "Money", main, lede, scripts=("money.js",))


# ------------------------------------------------------------------ playbooks.html
def playbooks_page(p: Portfolio, nav: dict, r: mn.Report) -> str:
    levers = r.levers()
    names = {sm.folder: s.name for sm, s in zip(r.subjects, p.subjects, strict=True)}

    def ref(x: str) -> str:
        folder, _, lever = x.partition(":")
        if x not in levers:
            return f"{esc(x)} (no money.toml yet)"
        sm, v = levers[x]
        return f'<a href="money.html#lv-{folder}-{lever}">{esc(names[folder])}: {esc(v.name)}</a> <span class="tag">{mn.STRENGTH[sm.strength(v)]}</span>'

    def products(pb: mn.Playbook) -> list[str]:
        folders = dict.fromkeys(x.partition(":")[0] for x in pb.seen)
        return [names.get(f, f) for f in folders]

    def backing(pb: mn.Playbook) -> list[int]:
        """Examples per strength level: one good example must not speak for the whole playbook."""
        got = [levers[x][0].strength(levers[x][1]) for x in pb.seen if x in levers]
        return [got.count(i) for i in range(len(mn.STRENGTH))]

    def proof(pb: mn.Playbook) -> str:
        none, company, indep = backing(pb)
        return f'<span class="tag">{indep} of {none + company + indep} with an independent result</span> <span class="tag">{company} company says so</span>'

    ordered = sorted(
        r.playbooks.playbook,
        key=lambda pb: (-backing(pb)[2], -len(products(pb)), pb.id),
    )
    rows = "".join(
        f'<tr data-pb="{pb.id}"><th scope="row"><a href="#{pb.id}">{pb.id} {esc(pb.name)}</a></th><td data-label="Seen in">{esc(", ".join(products(pb)))}</td>'
        f'<td class="n" data-label="Products">{len(products(pb))}</td><td data-label="Evidence">{proof(pb)}</td></tr>'
        for pb in ordered
    )
    table = f'<div class="pane"><table class="t stack compact"><thead><tr><th>Playbook</th><th>Seen in</th><th class="n">Products</th><th>Proof that it worked</th></tr></thead><tbody>{rows}</tbody></table></div>'
    li = lambda xs: "".join(f"<li>{esc(x)}</li>" for x in xs)
    blocks = "".join(
        f'<section class="card playbook" id="{pb.id}"><h2>{pb.id} {esc(pb.name)}</h2><p>{esc(pb.use_when)} {proof(pb)}</p>'
        f'<div class="two"><div><h3>Steps</h3><ol>{li(pb.steps)}</ol><h3>Needs</h3><ul>{li(pb.needs)}</ul></div>'
        f"<div><h3>Seen</h3><ul>{''.join(f'<li>{ref(x)}</li>' for x in pb.seen)}</ul>"
        f"<h3>Kenya {st.stamp('read')}</h3><p>{esc(pb.kenya)}</p><h3>Cheapest test</h3><p>{esc(pb.test)}</p><h3>What breaks it</h3><p>{esc(pb.breaks)}</p></div></div></section>"
        for pb in ordered
    )
    unused = "".join(
        f"<li>{ref(u.lever)}: {esc(u.why)}</li>" for u in r.playbooks.unused
    )
    if unused:
        blocks += f'<section class="card"><h2>Levers in no playbook</h2><ul>{unused}</ul></section>'
    lede = (
        f"Growth and money moves worth copying, from the {p.count_word} products. The grouping is ours; the proof column is counted, not typed: "
        f'an "{mn.STRENGTH[2]}" needs an outcome claim from someone other than the company.'
    )
    main = f"{head('Playbooks worth copying', esc(lede))}{table}{blocks}"
    return page_shell(p, nav, "playbooks", "Playbooks", main, lede)


# ------------------------------------------------------------------ build
def build(p: Portfolio) -> tuple[dict[str, str], mn.Report | None]:
    """({page: html}, report) for the money pages this portfolio has; raises MoneyError while a rule fails."""
    nav = nav_for(p)
    if "money" not in nav:
        return {}, None
    r = mn.load(p)
    if r.errors:
        raise MoneyError(r.errors)
    st.configure(SimpleNamespace(toml=p.cfg, claim_kind={}, picture_kind={}))
    pages = {"money": money_page(p, nav, r)}
    if "playbooks" in nav:
        pages["playbooks"] = playbooks_page(p, nav, r)
    return pages, r
