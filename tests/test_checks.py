from teardown_kit.checks import ungrounded
from teardown_kit.contracts import Claim


def mk(quote):
    return Claim(
        id="1", subject="s", open_code="x", quote=quote, source_url="u", source_file="f"
    )


def test_grounding_passes_real_quote_despite_whitespace():
    assert (
        ungrounded(
            [mk("median  absolute error")], {"f": "The Median absolute\nerror is 4.5%"}
        )
        == []
    )


def test_grounding_catches_fabricated_quote():  # live-fire: the gate must fire on a bad case
    bad = mk("proprietary 99% accuracy")
    assert ungrounded([bad], {"f": "The median absolute error is 4.5%"}) == [bad]


def test_missing_source_text_is_ungrounded():
    c = mk("anything")
    assert ungrounded([c], {}) == [c]
