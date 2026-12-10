"""The site package, on a tiny complete subject: build, check, the self-test's defects, and the config's refusals."""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import fixture

from teardown_kit.site.build import build
from teardown_kit.site.check import check
from teardown_kit.site.config import Config, SiteError
from teardown_kit.site.selftest import defects


@pytest.fixture()
def site(tmp_path):
    subject = fixture.make(tmp_path)
    out = tmp_path / "out"
    assert build(subject, subject / "site", out) == 0
    return subject, out


def test_builds_every_page_and_checks_clean(site):
    subject, out = site
    names = {p.name for p in out.glob("*.html")}
    assert names == {
        "index.html",
        "map.html",
        "teacher.html",
        "stages.html",
        "patterns.html",
        "decisions.html",
        "collisions.html",
        "gaps.html",
        "evidence.html",
        "gallery.html",
        "method.html",
    }
    assert check(subject, subject / "site", out) == 0
    index = (out / "index.html").read_text()
    assert "Claims by origin: Vendor site 2, Third-party 1" in index
    assert "THIRD-PARTY" in index and "OUR READ" in index


def test_check_catches_each_kind_of_defect(site):
    subject, out = site
    bad = subject.parent / "bad"
    shutil.copytree(out, bad, ignore=shutil.ignore_patterns("img"))
    (bad / "img").symlink_to(out / "img")
    page = bad / "teacher.html"
    page.write_text(
        re.sub(
            r'(<figure class="shot [^"]*"[^>]*>)<span class="stamp[^>]*>[^<]*</span>',
            r"\1",
            page.read_text(),
            count=1,
        )
    )
    assert check(subject, subject / "site", bad) == 1


def test_check_catches_a_wrong_claim_id(site):
    subject, out = site
    bad = subject.parent / "bad2"
    shutil.copytree(out, bad, ignore=shutil.ignore_patterns("img"))
    (bad / "img").symlink_to(out / "img")
    page = bad / "teacher.html"
    page.write_text(
        page.read_text().replace('data-ev="aaaa1111-01"', 'data-ev="zzzz-99"', 1)
    )
    assert check(subject, subject / "site", bad) == 1


def test_config_refuses_a_missing_stamp_kind(tmp_path):
    subject = fixture.make(tmp_path)
    toml = subject / "site" / "site.toml"
    toml.write_text(
        toml.read_text().replace(
            'tp = "tp"\n\n[stamp.picture]', 'tp = "copper"\n\n[stamp.picture]'
        )
    )
    with pytest.raises(SiteError):
        Config.load(subject, subject / "site")


def test_config_refuses_an_unknown_page(tmp_path):
    subject = fixture.make(tmp_path)
    toml = subject / "site" / "site.toml"
    toml.write_text(
        toml.read_text().replace(
            '"evidence", "gallery"', '"evidence", "gallery", "reweighting"'
        )
    )
    with pytest.raises(SiteError):
        Config.load(subject, subject / "site")


def test_a_disabled_page_is_not_linked(site):
    subject, _out = site
    toml = subject / "site" / "site.toml"
    toml.write_text(toml.read_text().replace('"decisions", "collisions", ', ""))
    out2 = subject.parent / "out2"
    assert build(subject, subject / "site", out2) == 0
    assert not (out2 / "decisions.html").exists()
    assert check(subject, subject / "site", out2) == 0


def test_self_test_defects_are_generated_and_one_is_caught(site):
    subject, out = site
    raw = {p.name: p.read_text() for p in out.glob("*.html")}
    cases = defects(raw)
    assert len(cases) >= 15
    bad = subject.parent / "bad3"
    shutil.copytree(out, bad, ignore=shutil.ignore_patterns("img"))
    (bad / "img").symlink_to(out / "img")
    what, page, pat, repl = next(
        c for c in cases if c[0] == "stage claim count off by one"
    )
    broken, n = re.subn(pat, repl, (bad / page).read_text(), count=1, flags=re.DOTALL)
    assert n == 1, what
    (bad / page).write_text(broken)
    assert check(subject, subject / "site", bad) == 1


def test_third_party_label_is_configurable(tmp_path):
    subject = fixture.make(tmp_path, third_party_label="THIRD-PARTY LIVE")
    out = tmp_path / "out"
    assert build(subject, subject / "site", out) == 0
    assert "THIRD-PARTY LIVE" in (out / "index.html").read_text()
    assert check(subject, subject / "site", out) == 0
