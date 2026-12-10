from teardown_kit.contracts import Seed
from teardown_kit.questions import count_bands, statement
from teardown_kit.subject import context, harvest, seeds_from_subject


def test_harvest_rules_match_path_and_query_never_the_host():
    seeds = [
        Seed(id="1", url="https://x.com/product/a"),
        Seed(id="2", url="https://x.com/blog/post"),
        Seed(id="3", url="https://x.com/pricing?ref=hn"),
        Seed(id="4", url="https://x.com/llms.txt"),
        Seed(
            id="5", url="https://blog.x.com/product"
        ),  # the host says blog; the path does not
    ]
    pages, llms = harvest(seeds, ["^/product", "^/pricing"], [r"\?", r"^/blog"])
    assert [s.url for s in pages] == [
        "https://x.com/product/a",
        "https://blog.x.com/product",
    ]
    assert [s.url for s in llms] == ["https://x.com/llms.txt"]


def test_no_include_rule_keeps_everything_but_still_excludes():
    seeds = [
        Seed(id="1", url="https://x.com/a"),
        Seed(id="2", url="https://x.com/blog/b"),
    ]
    pages, _ = harvest(seeds, [], ["^/blog"])
    assert [s.url for s in pages] == ["https://x.com/a"]


def test_seeds_keep_their_origin_and_context_reads_the_subject():
    s = seeds_from_subject(
        "subject: Acme\ndescription: a tool\nseeds: [https://a]\nthird_party: [https://b]\nflows:\n  - {name: f, blocks: [b1]}\n"
    )
    assert [(x.url, x.origin) for x in s] == [
        ("https://a", "vendor"),
        ("https://b", "third_party"),
    ]
    c = context("subject: Acme\ndescription: a tool\nvideo_origins: {u: third_party}\n")
    assert c["subject"] == "Acme" and c["description"] == "a tool"
    assert c["video_origins"] == {"u": "third_party"}


def test_a_count_is_a_choice_band_never_a_noul():
    q = count_bands("photos", "photos shown", ["0", "1-2", "3-5", "6+"])
    assert q.type == "choice" and q.options == ["0", "1-2", "3-5", "6+"]
    assert "how many photos" in q.instructions.lower()
    try:
        count_bands("x", "x", ["a", "a"])
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate bands must be refused")


def test_a_statement_is_one_positive_noul():
    q = statement("sso", "The product supports single sign-on.")
    assert q.type == "noul" and q.options is None
