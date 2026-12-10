"""The evidence stamp: one small label that says what kind of evidence an element rests on. Exactly four kinds, defined here once.

  stated  the vendor's own words, pictures or video
  mockup  a picture on the vendor's website (a marketing drawing, never a live session)
  tp      THIRD-PARTY: not the vendor. A recording of the real app by someone else, or a page, paper or press item; a place,
          not a promise of independence
  read    our inference or judgement: not something a source says

A subject may rename a kind's label (say THIRD-PARTY LIVE) and its definition in `site.toml [stamp.label]` / `[stamp.definition]`;
the four keys never change. A stamp is shape + text + pattern (see page.css), so it never relies on colour alone; its hover text
is added by page.js from window.SK. The check fails when a stamp is missing or wrong.
"""

DEFAULT_KINDS = {
    "stated": (
        "STATED",
        "The vendor's own words, pictures or video: text on its site, a claim in its video, a frame of its video or tour, or its own store listing.",
    ),
    "mockup": (
        "MOCK-UP",
        "A picture on the vendor's website, such as a marketing drawing or illustration, never a live session.",
    ),
    "tp": (
        "THIRD-PARTY",
        "Not the vendor's own site or channel: a recording of the real app by someone else, or a page, paper or press item. Not always independent.",
    ),
    "read": ("OUR READ", "Our inference or judgement, never something a source says."),
}
DEFAULT_WHERE = {
    "stated": "Chip groups and map entries that rest on a vendor claim, and every frame of a vendor video, tour or store listing.",
    "mockup": "Every picture from the vendor's website that is a drawing, a flowchart or an illustration.",
    "tp": "Every claim, frame, row and card part that rests on a document or recording that is not the vendor's own.",
    "read": "Verdicts, summaries, gaps, collision cards, the placement of a picture on a step, and any hand-off that rests on inference.",
}
KINDS: dict[str, tuple[str, str]] = dict(DEFAULT_KINDS)
WHERE: dict[str, str] = dict(DEFAULT_WHERE)
LABEL: dict[str, str] = {k: v[0] for k, v in KINDS.items()}
CLAIM_KIND: dict[str, str] = {}
PICTURE_KIND: dict[str, str] = {}


def configure(cfg) -> None:
    """Set the labels, the definitions and the origin -> kind maps from the subject's `site.toml` (in place, so importers see it)."""
    labels = cfg.toml.get("stamp", {}).get("label", {})
    defs = cfg.toml.get("stamp", {}).get("definition", {})
    where = cfg.toml.get("stamp", {}).get("where", {})
    for k, (label, definition) in DEFAULT_KINDS.items():
        KINDS[k] = (labels.get(k, label), defs.get(k, definition))
    LABEL.clear()
    LABEL.update({k: v[0] for k, v in KINDS.items()})
    WHERE.clear()
    WHERE.update({k: where.get(k, v) for k, v in DEFAULT_WHERE.items()})
    CLAIM_KIND.clear()
    CLAIM_KIND.update(cfg.claim_kind)
    PICTURE_KIND.clear()
    PICTURE_KIND.update(cfg.picture_kind)


def stamp(kind: str, extra: str = "") -> str:
    return f'<span class="stamp s-{kind}{extra}" data-kind="{kind}">{KINDS[kind][0]}</span>'
