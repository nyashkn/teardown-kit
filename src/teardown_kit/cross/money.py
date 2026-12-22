"""The money pass: each subject's `money/money.toml`, the portfolio's `data/playbooks.toml`, and the mechanical rules on both.

A rule failure is an `error` (nothing is built on it); a file that is not written yet is `missing` (reported, and the other pages still build).
Evidence strength is computed here from who speaks in an outcome claim, never typed.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from teardown_kit.checks import ungrounded
from teardown_kit.contracts import Claim
from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.cross.shell import (
    BANNED,
    RENDER_ACCIDENT,
    money_file,
    playbooks_file,
)

STRENGTH = ("seen, no result shown", "company says it worked", "independent result")
# hosts anyone can publish on, the company included (its videos, store listings, posts, press releases): the host does not say
# who speaks, so a claim there is independent only when it sits in a third-party claim set (`claims*3p*`)
PLATFORMS = (
    "youtube.com",
    "youtu.be",
    "apps.apple.com",
    "itunes.apple.com",
    "play.google.com",
    "storage.googleapis.com",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "x.com",
    "twitter.com",
    "medium.com",
    "prnewswire.com",
    "businesswire.com",
    "globenewswire.com",
)
_SPACED = re.compile(r"(?<![\d.,])\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)")
_NUM = re.compile(r"\d+(?:[.,'’]\d+)*")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Text = Field(min_length=1)
Ids = Field(min_length=1)


class Party(_Strict):
    id: str = Text
    name: str = Text
    role: Literal["payer", "user", "funder", "partner", "supplier"]


class Flow(_Strict):
    src: str = Field(alias="from", min_length=1)
    to: str = Text
    what: str = Text
    amount: str = ""
    basis: Literal["stated", "read"]
    claims: list[str] = Ids
    calc: str = ""


class Fact(_Strict):
    kind: Literal[
        "revenue", "funding", "acquisition", "users", "paying", "cost", "price"
    ]
    when: str = ""
    value: str = ""
    text: str = Text
    claims: list[str] = Ids
    calc: str = ""


class Hole(_Strict):
    what: str = Text
    tried: str = Text


class Lever(_Strict):
    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    name: str = Text
    stage: Literal["acquire", "activate", "expand", "monetise", "retain"]
    steps: list[str] = Field(min_length=1)
    needs: str = Text
    claims: list[str] = Ids
    outcome: str = ""
    outcome_claims: list[str] = Field(default_factory=list)


class Money(_Strict):
    subject: str = Text
    summary: str = Text
    vendor_domains: list[str] = Field(min_length=1)
    party: list[Party] = Field(default_factory=list)
    flow: list[Flow] = Field(default_factory=list)
    fact: list[Fact] = Field(default_factory=list)
    gap: list[Hole] = Field(default_factory=list)
    lever: list[Lever] = Field(default_factory=list)


class Playbook(_Strict):
    id: str = Field(pattern=r"^[A-Za-z0-9-]+$")
    name: str = Text
    use_when: str = Text
    steps: list[str] = Field(min_length=1)
    needs: list[str] = Field(min_length=1)
    seen: list[str] = Field(min_length=1)
    kenya: str = Text
    test: str = Text
    breaks: str = Text


class Unused(_Strict):
    lever: str = Text
    why: str = Text


class Playbooks(_Strict):
    playbook: list[Playbook] = Field(default_factory=list)
    unused: list[Unused] = Field(default_factory=list)


@dataclass
class Cited:
    claim: Claim
    independent: bool


@dataclass
class SubjectMoney:
    folder: str  # the subject folder's name: how playbooks refer to it
    path: Path
    money: Money | None = None  # None: not written, or it does not parse
    claims: dict[str, Cited] = field(
        default_factory=dict
    )  # the cited ones that resolve
    errors: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def strength(self, lever: Lever) -> int:
        if not lever.outcome:
            return 0
        return (
            2
            if any(
                self.claims[i].independent
                for i in lever.outcome_claims
                if i in self.claims
            )
            else 1
        )


@dataclass
class Report:
    subjects: list[SubjectMoney]
    playbooks: Playbooks | None
    errors: list[str]
    missing: list[str]

    def levers(self) -> dict[str, tuple[SubjectMoney, Lever]]:
        return {
            f"{s.folder}:{v.id}": (s, v)
            for s in self.subjects
            if s.money
            for v in s.money.lever
        }

    def strength(self, pb: Playbook) -> int:
        known = self.levers()
        return max(
            (known[r][0].strength(known[r][1]) for r in pb.seen if r in known),
            default=0,
        )


def _parse[T: BaseModel](f: Path, model: type[T]) -> tuple[T | None, list[str]]:
    try:
        return model.model_validate(tomllib.loads(f.read_text())), []
    except tomllib.TOMLDecodeError as e:
        return None, [f"{f.name}: {e}"]
    except ValidationError as e:
        return None, [
            f"{f.name}: {'.'.join(str(x) for x in err['loc'])}: {err['msg']}"
            for err in e.errors()
        ]


def _claim_index(
    subject: Path,
) -> tuple[dict[str, list[tuple[str, dict]]], list[str]]:
    """id -> [(claim set, record)] over `evidence/claims*/**/*.jsonl`, dropped sets left out."""
    out: dict[str, list[tuple[str, dict]]] = {}
    bad = []
    ev = subject / "evidence"
    for f in sorted(ev.glob("claims*/**/*.jsonl")):
        parts = f.relative_to(ev).parts
        if any("dropped" in x for x in parts):
            continue
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
                out.setdefault(r["id"], []).append((parts[0], r))
            except (ValueError, KeyError, TypeError):
                bad.append(f"evidence/{'/'.join(parts)}:{n} is not a claim record")
    return out, bad


def _on(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def independent(url: str, sets: set[str], vendor_domains: list[str]) -> bool:
    """Is this somebody other than the company speaking?"""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    vendor = [d.lower().removeprefix("www.") for d in vendor_domains]
    if not host or _on(host, vendor):
        return False
    return not _on(host, PLATFORMS) or any("3p" in s for s in sets)


def numbers(s: str) -> set[str]:
    """The numbers written in `s`, separators ignored ('R$ 1 000', '1,000' and '1000.00' are all '1000')."""
    joined = _SPACED.sub(lambda m: re.sub(r"\s", "", m[0]), s)
    return {re.sub(r"\D", "", re.sub(r"[.,]00$", "", t)) for t in _NUM.findall(joined)}


def prose_problems(where: str, obj: BaseModel) -> list[str]:
    """The words `cross check` refuses on any page, caught here in our own authored text."""
    out = []
    skip = {"claims", "outcome_claims", "vendor_domains", "seen", "lever", "id"}

    def walk(at: str, v) -> None:
        if isinstance(v, str):
            if m := BANNED.search(v) or RENDER_ACCIDENT.search(v):
                out.append(f"{at}: reword, '{m[0]}' is not allowed in the pages")
        elif isinstance(v, dict):
            for k, x in v.items():
                if k not in skip:
                    walk(f"{at}.{k}", x)
        elif isinstance(v, list):
            for i, x in enumerate(v, 1):
                walk(f"{at}[{i}]", x)

    for k, v in obj.model_dump().items():
        # a top-level table (`lever` in money.toml) is walked even though `lever` as a key holds a reference
        if isinstance(v, list) or k not in skip:
            walk(f"{where} {k}", v)
    return out


def load_subject(path: Path) -> SubjectMoney:
    path = Path(path).resolve()
    s = SubjectMoney(path.name, path)
    f = money_file(path)
    if not f.is_file():
        s.missing.append(f"{s.folder}: {f.relative_to(path)} is missing")
        return s
    s.money, errors = _parse(f, Money)
    if s.money is None:
        s.errors = [f"{s.folder}: {e}" for e in errors]
        return s
    m = s.money
    bad: list[str] = []

    for what, ids in (
        ("party", [x.id for x in m.party]),
        ("lever", [x.id for x in m.lever]),
    ):
        bad += [f"{what} id '{i}' is used twice" for i, n in Counter(ids).items() if n > 1]  # fmt: skip
    parties = {x.id for x in m.party}
    if "company" in parties:
        bad.append("party id 'company' is implicit: do not declare it")
    parties.add("company")
    for n, fl in enumerate(m.flow, 1):
        bad += [f"flow {n}: party '{x}' is not declared" for x in (fl.src, fl.to) if x not in parties]  # fmt: skip
        if fl.src == fl.to:
            bad.append(f"flow {n}: from and to are both '{fl.src}'")
    for v in m.lever:
        if v.outcome and not v.outcome_claims:
            bad.append(f"lever '{v.id}': outcome needs outcome_claims")
        if v.outcome_claims and not v.outcome:
            bad.append(f"lever '{v.id}': outcome_claims without an outcome")

    cited = [(f"flow {n}", x.claims) for n, x in enumerate(m.flow, 1)]
    cited += [(f"fact {n}", x.claims) for n, x in enumerate(m.fact, 1)]
    for v in m.lever:
        cited.append((f"lever '{v.id}'", v.claims + v.outcome_claims))
    index, broken = _claim_index(path)
    bad += broken
    texts: dict[str, str] = {}
    seen: set[str] = set()
    for where, ids in cited:
        for i in ids:
            if i in seen:
                continue
            seen.add(i)
            recs = index.get(i)
            if not recs:
                bad.append(f"{where}: claim '{i}' is in no evidence/claims* set")
                continue
            if len({str(r.get("quote", "")).strip() for _, r in recs}) > 1:
                bad.append(f"{where}: claim id '{i}' names different quotes in {', '.join(sorted({d for d, _ in recs}))}")  # fmt: skip
                continue
            try:
                c = Claim.model_validate(recs[0][1])
            except ValidationError as e:
                err = e.errors()[0]
                bad.append(f"{where}: claim '{i}' is not a valid claim ({'.'.join(map(str, err['loc']))}: {err['msg']})")  # fmt: skip
                continue
            if c.source_file not in texts:
                src = path / c.source_file
                texts[c.source_file] = (
                    src.read_text(errors="replace") if src.is_file() else ""
                )
            if not c.quote.strip() or ungrounded([c], texts):
                bad.append(f"{where}: claim '{i}': its quote is not in {c.source_file}")
                continue
            s.claims[i] = Cited(
                c, independent(c.source_url, {d for d, _ in recs}, m.vendor_domains)
            )

    quoted = [("flow", "amount", m.flow), ("fact", "value", m.fact)]
    for what, key, rows in quoted:
        for n, x in enumerate(rows, 1):
            if x.calc or not all(i in s.claims for i in x.claims):
                continue  # ours (calc says how), or the claims are already reported
            have = set().union(*(numbers(s.claims[i].claim.quote) for i in x.claims))
            if lost := sorted(numbers(getattr(x, key)) - have):
                bad.append(f"{what} {n}: {key} '{getattr(x, key)}': {', '.join(lost)} is in no cited quote (set calc if we computed it)")  # fmt: skip

    bad += prose_problems("money.toml", m)
    s.errors = [f"{s.folder}: {e}" for e in bad]
    return s


def load(p: Portfolio) -> Report:
    subjects = [load_subject(s.path) for s in p.subjects]
    errors = [e for s in subjects for e in s.errors]
    missing = [e for s in subjects for e in s.missing]
    f = playbooks_file(p)
    pbs = None
    if not f.is_file():
        missing.append(f"{f.relative_to(p.root)} is missing")
    else:
        pbs, bad = _parse(f, Playbooks)
        errors += bad
    report = Report(subjects, pbs, errors, missing)
    if pbs is None:
        return report

    errors += prose_problems("playbooks.toml", pbs)
    errors += [f"playbooks.toml: playbook id '{i}' is used twice" for i, n in Counter(x.id for x in pbs.playbook).items() if n > 1]  # fmt: skip
    known = report.levers()
    # a subject whose money.toml is absent or does not parse is reported above; its refs cannot be resolved yet
    unread = {s.folder for s in subjects if s.money is None}
    placed: dict[str, list[str]] = {}
    for x in pbs.playbook:
        for r in x.seen:
            placed.setdefault(r, []).append(x.id)
    for u in pbs.unused:
        placed.setdefault(u.lever, []).append("unused")
    for ref, where in placed.items():
        if len(where) > 1:
            errors.append(
                f"playbooks.toml: {ref} is placed more than once ({', '.join(where)})"
            )
        if ref not in known and ref.partition(":")[0] not in unread:
            errors.append(f"playbooks.toml: {where[0]} names {ref}, which is no lever")
    errors += [f"playbooks.toml: lever {r} is in no playbook and not in [[unused]]" for r in known if r not in placed]  # fmt: skip
    return report
