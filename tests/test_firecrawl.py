import stat

import pytest

from teardown_kit import registry, runner
from teardown_kit.contracts import Seed, SourceDoc
from teardown_kit.providers import firecrawl
from teardown_kit.subject import seed_id, seeds_from_subject

STUB = """#!/bin/bash
cmd=$1; url=$2; out=""
while [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done
case $cmd in
  map) echo '{"success":true,"data":{"links":[{"url":"https://x.com/a","title":"A"},{"url":"https://other.com/b"}]}}' > "$out" ;;
  scrape) case $url in
    *fail*) echo boom >&2; exit 1 ;;
    *gone*) printf '# Page not found\\n%s' "$(head -c 900 /dev/zero | tr '\\0' x)" > "$out" ;;
    *thin*) echo tiny > "$out" ;;
    *) head -c 900 /dev/zero | tr '\\0' y > "$out" ;;
  esac ;;
esac
"""


@pytest.fixture
def stub(tmp_path):
    p = tmp_path / "firecrawl"
    p.write_text(STUB)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def write_in(tmp_path, urls, name="in"):
    d = tmp_path / name
    d.mkdir()
    (d / "s.jsonl").write_text(
        "".join(Seed(id=seed_id(u), url=u).model_dump_json() + "\n" for u in urls)
    )
    return d


def test_map_keeps_same_host_only(tmp_path, stub):
    d = write_in(tmp_path, ["https://x.com"])
    runner.run_stage(
        "discover", "firecrawl_map", d, tmp_path / "o", params={"bin": stub}
    )
    urls = sorted(r.url for r in runner.read_records(tmp_path / "o", Seed))
    assert urls == ["https://x.com", "https://x.com/a"]


def test_scrape_classifies_gaps_and_writes_block_files(tmp_path, stub):
    urls = [
        "https://x.com/ok",
        "https://x.com/fail",
        "https://x.com/gone",
        "https://x.com/thin",
    ]
    d = write_in(tmp_path, urls)
    corpus = tmp_path / "corpus"
    runner.run_stage(
        "harvest",
        "firecrawl_scrape",
        d,
        tmp_path / "o",
        params={"bin": stub, "corpus_dir": str(corpus)},
    )
    got = {
        r.url.rsplit("/", 1)[1]: r
        for r in runner.read_records(tmp_path / "o", SourceDoc)
    }
    assert {k: v.gap for k, v in got.items()} == {
        "ok": None,
        "fail": "blocked",
        "gone": "absent",
        "thin": "thin",
    }
    assert got["ok"].file and not (corpus / f"{got['ok'].id}.block.txt").exists()
    assert (
        "gap: absent" in (corpus / f"{got['gone'].id}.block.txt").read_text()
    )  # soft 404 is a gap, not content


def test_seeds_from_subject_marks_third_party():
    s = seeds_from_subject("seeds: [https://a.com]\nthird_party: [https://b.com]\n")
    assert [(x.url, x.origin) for x in s] == [
        ("https://a.com", "vendor"),
        ("https://b.com", "third_party"),
    ]


def test_registered_in_registry():
    assert {p.name for p in registry.all_providers()} >= {
        "firecrawl_map",
        "firecrawl_scrape",
    }


def test_rate_limit_is_retried_after_advertised_wait(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(firecrawl, "_sleep", waits.append)
    flag = tmp_path / "n"
    p = tmp_path / "firecrawl"
    p.write_text(
        '#!/bin/bash\nout=""\nwhile [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done\n'
        f'if [ ! -e {flag} ]; then touch {flag}; echo "Rate limit exceeded. retry after 50s" >&2; exit 1; fi\n'
        'head -c 900 /dev/zero | tr "\\0" z > "$out"\n'
    )
    p.chmod(0o755)
    d = write_in(tmp_path, ["https://x.com/p"])
    runner.run_stage(
        "harvest",
        "firecrawl_scrape",
        d,
        tmp_path / "o",
        params={"bin": str(p), "corpus_dir": str(tmp_path / "c")},
    )
    (doc,) = runner.read_records(tmp_path / "o", SourceDoc)
    assert doc.gap is None and waits == [51]


def test_shared_slot_backoff_without_an_advertised_wait_grows(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(firecrawl, "_sleep", waits.append)
    flag = tmp_path / "n"
    p = tmp_path / "firecrawl"
    p.write_text(
        '#!/bin/bash\nout=""\nwhile [ $# -gt 0 ]; do [ "$1" = "-o" ] && out=$2; shift; done\n'
        f'if [ ! -e {flag} ]; then touch {flag}; echo "Too many requests" >&2; exit 1; fi\n'
        f'if [ ! -e {flag}b ]; then touch {flag}b; echo "429" >&2; exit 1; fi\n'
        'head -c 900 /dev/zero | tr "\\0" z > "$out"\n'
    )
    p.chmod(0o755)
    d = write_in(tmp_path, ["https://x.com/p"])
    runner.run_stage(
        "harvest",
        "firecrawl_scrape",
        d,
        tmp_path / "o",
        params={"bin": str(p), "corpus_dir": str(tmp_path / "c")},
    )
    assert len(waits) == 2 and waits[1] > waits[0]
