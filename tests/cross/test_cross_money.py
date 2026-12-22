"""The money pass: every mechanical rule fails on a bad file, strength follows who is speaking, and the two pages build, survive `cross site` and check."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from teardown_kit.cli import main
from teardown_kit.cross import check as cc
from teardown_kit.cross import money
from teardown_kit.cross.analysis import Analysis
from teardown_kit.cross.pack import Pack
from teardown_kit.cross.portfolio import Portfolio
from teardown_kit.cross.selftest import selftest
from teardown_kit.cross.site import Site

# id, subject, quote, url
CLAIMS = [
    ("m-01", "alpha", "Teachers pay $9.99 a month for Premium.", "https://alpha.example/pricing"),
    ("m-02", "alpha", "Alpha is now used in 1,000 schools.", "https://news.example/alpha"),
    ("m-03", "alpha", "Our free plan doubled sign-ups.", "https://www.alpha.example/blog"),
    ("m-04", "beta", "Schools pay per seat.", "https://beta.example/schools"),
]  # fmt: skip

ALPHA = """
subject = "Alpha"
summary = "Teachers subscribe to Premium."
vendor_domains = ["alpha.example"]

[[party]]
id = "teacher"
name = "Teachers"
role = "payer"

[[party]]
id = "school"
name = "Schools"
role = "funder"

[[flow]]
from = "teacher"
to = "company"
what = "Premium subscription"
amount = "$9.99 a month"
basis = "stated"
claims = ["m-01"]

[[flow]]
from = "company"
to = "teacher"
what = "Free marking of one class"
basis = "read"
claims = ["m-03"]

[[flow]]
from = "school"
to = "teacher"
what = "Airtime to upload"
basis = "read"
claims = ["m-02"]

[[fact]]
kind = "users"
value = "1000 schools"
text = "Schools using it"
claims = ["m-02"]

[[gap]]
what = "No revenue figure is public"
tried = "press and filings"

[[lever]]
id = "free-teacher"
name = "Free for one teacher"
stage = "acquire"
steps = ["sign up free", "add one class"]
needs = "a teacher can start alone"
claims = ["m-03"]
outcome = "1,000 schools"
outcome_claims = ["m-02"]

[[lever]]
id = "reasons"
name = "A reason with every mark"
stage = "retain"
steps = ["show why"]
needs = "marks a teacher can defend"
claims = ["m-01"]
"""

BETA = """
subject = "Beta"
summary = "Schools pay per seat."
vendor_domains = ["beta.example"]

[[party]]
id = "school"
name = "Schools"
role = "payer"

[[flow]]
from = "school"
to = "company"
what = "Seats"
basis = "stated"
claims = ["m-04"]

[[lever]]
id = "per-seat"
name = "Priced per seat"
stage = "monetise"
steps = ["sell seats"]
needs = "a school budget"
claims = ["m-04"]
"""

PLAYBOOKS = """
[[playbook]]
id = "PB01"
name = "Teacher starts free, the school pays later"
use_when = "teachers choose their own tools"
steps = ["give one class free", "sell seats to the school"]
needs = ["a school budget"]
seen = ["alpha:free-teacher", "beta:per-seat"]
kenya = "M-Pesa for the teacher, an invoice for the school"
test = "20 teachers, 5 ask their head within a month"
breaks = "schools that never pay"

[[unused]]
lever = "alpha:reasons"
why = "a product choice, not a growth move"
"""


@pytest.fixture()
def port(root) -> Path:
    """The example portfolio with a money file in both subjects, its playbooks and the claims they cite."""
    for cid, s, quote, url in CLAIMS:
        d = root / s
        (d / "corpus" / "money").mkdir(parents=True, exist_ok=True)
        (d / "corpus" / "money" / f"{cid}.md").write_text(f"intro\n{quote}\nmore")
        (d / "evidence" / "claims-money").mkdir(parents=True, exist_ok=True)
        rec = {"id": cid, "subject": s, "open_code": "money", "quote": quote, "source_url": url, "source_file": f"corpus/money/{cid}.md"}  # fmt: skip
        (d / "evidence" / "claims-money" / f"{cid}.jsonl").write_text(json.dumps(rec))
    for s, text in (("alpha", ALPHA), ("beta", BETA)):
        (root / s / "money").mkdir()
        (root / s / "money" / "money.toml").write_text(text)
    (root / "data" / "playbooks.toml").write_text(PLAYBOOKS)
    return root


def problems(root: Path) -> str:
    r = money.load(Portfolio.load(root))
    return "\n".join([*r.missing, *r.errors])


def full_site(root: Path):
    an = Analysis(Portfolio.load(root))
    Pack(an).write()
    site = Site(an)
    pages = site.write()
    return an, site, pages


def test_the_fixture_passes_every_rule(port, capsys):
    assert problems(port) == ""
    assert main(["money", "check", "--portfolio", str(port)]) == 0
    assert main(["money", "check", "--subject", str(port / "alpha")]) == 0
    assert "money ok: 1 subjects, 3 flows, 1 facts, 2 levers" in capsys.readouterr().out


@pytest.mark.parametrize(
    "rel, old, new, want",
    [
        ("alpha/money/money.toml", 'claims = ["m-01"]', 'claims = ["nope"]', "claim 'nope' is in no evidence/claims* set"),
        ("alpha/money/money.toml", 'claims = ["m-01"]', "claims = []", "flow.0.claims"),
        ("alpha/money/money.toml", 'from = "teacher"', 'from = "parent"', "party 'parent' is not declared"),
        ("alpha/money/money.toml", 'amount = "$9.99 a month"', 'amount = "$19.99 a month"', "1999 is in no cited quote"),
        ("alpha/money/money.toml", 'value = "1000 schools"', 'value = "3000 schools"', "3000 is in no cited quote"),
        ("alpha/money/money.toml", 'outcome_claims = ["m-02"]', "outcome_claims = []", "outcome needs outcome_claims"),
        ("alpha/money/money.toml", 'id = "reasons"', 'id = "free-teacher"', "lever id 'free-teacher' is used twice"),
        ("alpha/money/money.toml", 'basis = "stated"', 'basis = "guess"', "flow.0.basis"),
        ("alpha/money/money.toml", 'needs = "a teacher', 'typo = 1\nneeds = "a teacher', "lever.0.typo"),
        ("alpha/money/money.toml", "Teachers subscribe", "Teachers leverage", "'leverage' is not allowed"),
        ("alpha/corpus/money/m-01.md", "$9.99", "$8.00", "its quote is not in corpus/money/m-01.md"),
        ("data/playbooks.toml", 'seen = ["alpha:free-teacher", ', "seen = [", "lever alpha:free-teacher is in no playbook"),
        ("data/playbooks.toml", 'lever = "alpha:reasons"', 'lever = "beta:per-seat"', "beta:per-seat is placed more than once"),
        ("data/playbooks.toml", '"beta:per-seat"]', '"beta:per-seat", "beta:ghost"]', "names beta:ghost, which is no lever"),
    ],
)  # fmt: skip
def test_each_rule_fails_on_a_bad_file(port, edit, rel, old, new, want, capsys):
    edit(port, rel, old, new)
    assert want in problems(port)
    assert main(["money", "check", "--portfolio", str(port)]) == 1
    # nothing is built on a failed rule
    assert main(["money", "build", "--portfolio", str(port)]) == 1
    assert not (port / "out" / "site" / "money.html").exists()


def test_a_claim_id_that_means_two_quotes_is_refused(port):
    other = {"id": "m-01", "quote": "something else", "source_url": "https://alpha.example/x"}  # fmt: skip
    (port / "alpha" / "evidence" / "claims-dedup" / "dup.jsonl").write_text(
        json.dumps(other)
    )
    assert "claim id 'm-01' names different quotes" in problems(port)


def test_a_computed_number_needs_no_quote(port, edit):
    edit(port, "alpha/money/money.toml", 'amount = "$9.99 a month"', 'amount = "$120 a year"\ncalc = "12 x 9.99, rounded"')  # fmt: skip
    assert problems(port) == ""


def test_numbers_ignore_separators():
    assert money.numbers("R$ 1 000 or 1,000.00, R$39,90 in 2024") == {
        "1000",
        "3990",
        "2024",
    }


@pytest.mark.parametrize(
    "url, sets, independent",
    [
        ("https://news.example/a", {"claims-money"}, True),
        ("https://www.alpha.example/blog", {"claims-3p"}, False),
        ("https://help.alpha.example/x", {"claims"}, False),
        ("https://www.youtube.com/watch?v=1", {"claims-video"}, False),  # the vendor's own video
        ("https://www.youtube.com/watch?v=1", {"claims-video-3p", "claims-dedup"}, True),
        ("https://www.prnewswire.com/alpha", {"claims-money"}, False),  # the company's own release
    ],
)  # fmt: skip
def test_who_counts_as_independent(url, sets, independent):
    assert money.independent(url, sets, ["alpha.example"]) is independent


def test_evidence_strength_is_computed_from_the_outcome_claims(port, edit):
    def strength() -> int:
        r = money.load(Portfolio.load(port))
        return r.strength(r.playbooks.playbook[0])

    assert strength() == 2
    edit(port, "alpha/money/money.toml", 'outcome = "1,000 schools"\noutcome_claims = ["m-02"]', 'outcome = "sign-ups doubled"\noutcome_claims = ["m-03"]')  # fmt: skip
    assert strength() == 1
    edit(port, "alpha/money/money.toml", 'outcome = "sign-ups doubled"\noutcome_claims = ["m-03"]', "")  # fmt: skip
    assert strength() == 0


def test_the_pages_survive_cross_site_and_pass_check_and_selftest(port, capsys):
    an, site, pages = full_site(port)
    assert {"money", "playbooks"} <= set(pages)
    for name in pages:
        html = (site.out / f"{name}.html").read_text()
        assert 'href="money.html"' in html and 'href="playbooks.html"' in html, (
            name
        )  # every page links them
    out = (site.out / "money.html").read_text()
    assert '<svg viewBox="0 0 960' in out and 'class="fa read"' in out
    assert (
        'href="https://alpha.example/pricing" target="_blank" rel="noopener">m-01</a>'
        in out
        and "<q>Teachers pay $9.99 a month for Premium.</q>" in out
    )
    books = (site.out / "playbooks.html").read_text()
    assert 'href="money.html#lv-alpha-free-teacher"' in books
    assert books.index("<table") < books.index('class="card playbook"')
    found, _ = cc.check(an, site.out, "skip")
    assert found == []
    assert selftest(an, site.out, "skip") == 0
    assert "caught  [money] a money quote edited" in capsys.readouterr().out


def test_a_changed_money_file_makes_the_built_pages_stale(port, edit):
    an, site, _ = full_site(port)
    edit(port, "alpha/money/money.toml", "Premium subscription", "Premium plan")
    found, _ = cc.check(an, site.out, "skip")
    assert any("[money] money: is not what" in p for p in found)


def test_money_build_alone_writes_both_pages(port, capsys):
    assert main(["money", "build", "--portfolio", str(port)]) == 0
    built = sorted(p.name for p in (port / "out" / "site").glob("*.html"))
    assert built == ["money.html", "playbooks.html"]


def test_missing_files_are_reported_and_the_rest_still_builds(port, capsys):
    (port / "beta" / "money" / "money.toml").unlink()
    (port / "data" / "playbooks.toml").unlink()
    assert main(["money", "check", "--portfolio", str(port)]) == 1
    out = capsys.readouterr().out
    assert "beta: money/money.toml is missing" in out
    assert "data/playbooks.toml is missing" in out
    assert main(["money", "build", "--portfolio", str(port)]) == 0
    site = port / "out" / "site"
    assert not (site / "playbooks.html").exists()
    html = (site / "money.html").read_text()
    assert "No <code>money/money.toml</code> yet" in html
    assert "playbooks.html" not in html


def test_a_playbook_ref_to_an_unwritten_subject_is_not_an_error(port):
    (port / "beta" / "money" / "money.toml").unlink()
    r = money.load(Portfolio.load(port))
    assert r.errors == [] and r.missing
    assert main(["money", "build", "--portfolio", str(port)]) == 0
    assert "beta:per-seat (no money.toml yet)" in (
        port / "out" / "site" / "playbooks.html"
    ).read_text()  # fmt: skip
