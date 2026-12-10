import stat

from teardown_kit import runner
from teardown_kit.contracts import Seed, SourceDoc
from teardown_kit.providers import tavily

STUB = """#!/bin/bash
cmd=""; url=""
for a in "$@"; do
  case "$a" in search|extract) cmd=$a ;; *://*) url=$a ;; esac
done
if [ "$cmd" = search ]; then
  echo '{"results":[{"url":"https://p.test/a","title":"A","content":"about it"},{"url":"https://p.test/b","title":"B","content":"excluded"}]}'
else
  case "$url" in
    *refuse*) echo '{"failed_results":[{"url":"'$url'","error":"403 Forbidden"}],"results":[]}' ;;
    *empty*) echo '{"results":[{"url":"'$url'","raw_content":""}]}' ;;
    *) echo '{"results":[{"url":"'$url'","raw_content":"# Page: A long enough extraction of the page body that passes the minimum character count for a real page, so the provider records content and not a thin gap."}]}' ;;
  esac
fi
"""


def bin_(tmp_path, body=STUB):
    p = tmp_path / "tvly"
    p.write_text(body)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def write_in(tmp_path, urls):
    d = tmp_path / "in"
    d.mkdir()
    (d / "s.jsonl").write_text(
        "".join(
            Seed(id=str(i), url=u).model_dump_json() + "\n" for i, u in enumerate(urls)
        )
    )
    return d


def test_search_keeps_matching_hits_and_drops_the_rest(tmp_path):
    d = write_in(tmp_path, ["https://x.test"])
    runner.run_stage(
        "discover",
        "tavily",
        d,
        tmp_path / "o",
        params={"queries": "one|two", "bin": bin_(tmp_path), "exclude": "excluded"},
    )
    assert [s.url for s in runner.read_records(tmp_path / "o", Seed)] == [
        "https://p.test/a"
    ]


def test_extract_classifies_refusal_and_empty_as_gaps(tmp_path):
    d = write_in(
        tmp_path, ["https://p.test/ok", "https://p.test/refuse", "https://p.test/empty"]
    )
    runner.run_stage(
        "harvest",
        "tavily",
        d,
        tmp_path / "o",
        params={
            "bin": bin_(tmp_path),
            "corpus_dir": str(tmp_path / "c"),
            "min_chars": "50",
        },
    )
    got = {r.url: r.gap for r in runner.read_records(tmp_path / "o", SourceDoc)}
    assert got == {
        "https://p.test/ok": None,
        "https://p.test/refuse": "blocked",
        "https://p.test/empty": "absent",
    }


def test_a_rate_limit_is_waited_out(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(tavily, "_sleep", waits.append)
    flag = tmp_path / "done"
    body = f"""#!/bin/bash
if [ ! -e {flag} ]; then touch {flag}; echo "429 too many requests" >&2; exit 1; fi
echo '{{"results":[{{"url":"https://p.test/a","raw_content":"long enough text for the page body here, past the two hundred character minimum so the provider records content and not a thin gap; this sentence exists only to reach that count."}}]}}'
"""
    d = write_in(tmp_path, ["https://p.test/a"])
    runner.run_stage(
        "harvest",
        "tavily",
        d,
        tmp_path / "o",
        params={
            "bin": bin_(tmp_path, body),
            "corpus_dir": str(tmp_path / "c"),
            "min_chars": "50",
        },
    )
    (doc,) = runner.read_records(tmp_path / "o", SourceDoc)
    assert doc.gap is None and waits == [5]
