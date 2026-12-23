"""Stage contracts. Records cross stage boundaries as JSONL of these models (ADR 0002)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Grade = Literal["A", "B", "C"]  # vendor self-description is B, never A
Origin = Literal["vendor", "third_party"]
DataOrigin = Literal[
    "proprietary", "licensed", "public_record", "client_supplied", "derived", "unknown"
]
Gap = Literal["blocked", "absent", "thin"]


class Seed(BaseModel):
    id: str
    url: str
    segment: str | None = None
    origin: Origin = "vendor"
    title: str | None = None


class SourceDoc(BaseModel):
    id: str
    url: str
    file: str
    sha256: str
    origin: Origin = "vendor"
    segment: str | None = None
    fetched_at: str | None = None
    gap: Gap | None = None  # a failed fetch is a gap artifact, never an absence


class DataInput(BaseModel):
    name: str
    origin: DataOrigin = "unknown"
    grain: str | None = None
    freshness: str | None = None
    geography: str | None = None


class Claim(BaseModel):
    id: str
    subject: str
    segment: str | None = None
    open_code: str  # label-free: no category field at extraction (ADR 0005)
    quote: str
    source_url: str
    source_file: str
    grade: Grade = "B"
    data_inputs: list[DataInput] = Field(default_factory=list)
    client_outputs: list[str] = Field(default_factory=list)


class Question(BaseModel):
    id: str
    type: Literal["noul", "choice", "score"]
    instructions: str
    options: list[str] | None = None
    state: dict[str, str] = Field(
        default_factory=dict
    )  # entity context, e.g. {"company": ..., "website": ...}


class Verdict(BaseModel):
    question_id: str
    provider: str
    answer: str | float | None = None
    confidence: float | None = None
    citations: list[str] = Field(default_factory=list)
    refusal: bool = False  # answer-or-refusal: never a silent guess


class DecisionRequest(BaseModel):
    """One Decisions API call: `body` is sent as is, `meta` is stored with the answer."""

    meta: dict[str, str]
    body: dict


class DecisionRow(BaseModel):
    """One cached answer of a decision model."""

    product: str
    id: str
    qset: str
    key: str  # sha1 of the request body
    model: str
    cost: float = 0
    tokens: int | None = None
    answers: dict


class Block(BaseModel):
    id: str
    name: str
    position: str  # position on the single derivation axis
    claim_ids: list[str] = Field(default_factory=list)


class Assignment(BaseModel):
    claim_id: str
    block_id: str
    confidence: float | None = None
    provider: str | None = None


class DataSource(BaseModel):
    """A data source the product relies on (ADR 0005, 0007). `origin` is how it is ACQUIRED, `vendor_tag` what the
    vendor calls it; they may disagree. Grade B = a document names it, C = inferred from a feature (hypothesis)."""

    id: str
    name: str
    origin: DataOrigin = "unknown"
    vendor_tag: str | None = None
    kind: str = "other"  # e.g. transaction_registry, listing_portal, market_data_vendor, client_documents
    aliases: list[str] = Field(default_factory=list)
    geography: list[str] = Field(default_factory=list)
    grain: str | None = None
    freshness: str | None = None
    grade: Grade = "C"
    evidence_claim_ids: list[str] = Field(default_factory=list)


class LineageEdge(BaseModel):
    """feature <- data source, for one segment, with what the client receives. Every edge cites claims."""

    source_id: str
    feature: str
    segment: str | None = None
    client_output: str | None = None
    claim_ids: list[str] = Field(default_factory=list)
    grade: Grade = "C"


class Screen(BaseModel):
    """One captured product-UI image: a web screenshot/page image or a video frame. `kind` is how it was captured;
    `image_kind` is what the classifier says it shows. A failed capture is a gap record (file=""), never an absence."""

    id: str
    url: str  # page url (web_page) or video url with &t= (video_frame)
    file: str
    kind: Literal["web_page", "video_frame"]
    sha256: str
    block_id: str | None = None
    caption: str | None = None
    source_video: str | None = None
    t_seconds: float | None = None
    image_url: str | None = None  # the <img>/og:image source, for page images
    variant: str | None = None  # fold | full | section | page_image | frame
    width: int | None = None
    height: int | None = None
    image_kind: str | None = (
        None  # product_ui, dashboard_or_chart, ... (gemini_decisions)
    )
    confidence: float | None = None
    has_text: float | None = None  # P(image carries readable text or numbers)
    flagged: bool = False  # low confidence or refusal: kept, not trusted
    gap: Gap | None = None


class Clip(BaseModel):
    """A span of a video, or a whole video, judged as one item (ADR 0009). `file` is the local mp4 cut for the span;
    "" means the whole video, which is sent by its public url. `source_file` is the full download the clip was cut
    from, when it was kept, so frames can be taken from the original. A failed download is a gap record, never an
    absence."""

    id: str
    url: str  # the public video url
    start_s: float = 0.0
    end_s: float | None = None  # None: a whole video whose length is not known
    file: str = ""
    sha256: str = ""
    origin: Origin | None = None
    source_file: str | None = None
    width: int | None = None
    height: int | None = None
    gap: Gap | None = None


class MomentAnswer(BaseModel):
    """One bank question's answer: the option key (choice), P(true) (noul) or the expected level (score)."""

    value: str | float
    confidence: float | None = None
    model: str | None = None  # who answered (escalation: a stronger model)


class Moment(BaseModel):
    """One item (a page image, a video frame, a clip or a whole video) answered against a question bank (ADR 0009).
    `answers` holds only real answers; everything else is a flag, never a guess: refusal:Q and missing:Q (the model
    did not answer Q), escalation_refusal:Q, uncertain:Q (still uncertain after any escalation), not_escalated:R,
    rejected:N and error:N (a failed request), not_sent:R (a cap stopped sending), no_image, no_clip, too_big:MB. A
    clip's answers are per clip: its times are the clip's bounds, not moments inside it. `bank_sha` says which bank
    the answers are for."""

    id: str  # the Screen or Clip id
    file: str
    url: str
    kind: Literal["web_page", "video_frame", "video_clip", "video_whole"]
    sha256: str
    source_video: str | None = None
    t_seconds: float | None = (
        None  # a frame's time; a clip has start_s and end_s instead
    )
    start_s: float | None = None
    end_s: float | None = None
    source_file: str | None = None  # a clip's full download, when kept
    origin: Origin | None = None
    bank_sha: str
    answers: dict[str, MomentAnswer] = Field(default_factory=dict)
    flags: list[str] = Field(default_factory=list)
    gap: Gap | None = None


class Review(BaseModel):
    """One public app-store review or rating, or a gap record for a store or storefront that refused. Reviewer names and
    avatars are never kept. `themes` are OUR READ (keyword rules or a hand read), never a store's own label."""

    id: str
    source: Literal["google_play", "app_store"]
    app: str
    date: str = ""  # "" on a gap record
    rating: int | None = None
    title: str | None = None
    text: str = ""
    script: str | None = None  # latin, devanagari, mixed, other, none
    country: str | None = (
        None  # the storefront queried; a reviewer's own country is not exposed
    )
    country_basis: str | None = None
    pulled_lang: str | None = None
    app_version: str | None = None
    thumbs_up: int | None = None
    dev_reply: str | None = None
    dev_reply_date: str | None = None
    url: str | None = None
    themes: list[str] = Field(default_factory=list)
    gap: Gap | None = None


class NewTerm(BaseModel):
    """A lens term a subject's decisions needed that no published lens defines: one line, or it is not a term."""

    key: str
    name: str
    definition: str


class LensTag(BaseModel):
    """A decision's tie to a lens: an existing term id from lenses/*.yml, or a new term defined on the row."""

    lens: str
    term: str | None = None
    new: NewTerm | None = None


class Decision(BaseModel):
    """One micro design decision seen on a screen (or, marked `seen=string`, read from the product's UI strings only).
    `box` is [x, y, width, height] in percent of the image. `why_by=stated` needs a claim; `read` is OUR READ.
    Stamps (STATED / MOCK-UP / THIRD-PARTY LIVE / OUR READ) are decided once per subject from a picture's origin; a row
    may keep the stamp the subject's site needs (`stamp`), the loader never derives it."""

    id: str
    title: str
    screen: str | None = None
    also: list[str] = Field(default_factory=list)
    box: list[float] | None = None
    seen: Literal["screen", "string"] = "screen"
    element: str
    kind: str | None = (
        None  # the screen class (result, feedback, analytics, ...) when the subject has one
    )
    what: str
    communicates: str | None = None
    why: str
    why_by: Literal["read", "stated"] = "read"
    claims: list[str] = Field(default_factory=list)
    why_claims: list[str] = Field(
        default_factory=list
    )  # claims behind the stated reason (graide kept them apart)
    lens: list[LensTag] = Field(default_factory=list)
    actor: str | None = None
    stage: str | None = None  # a block id of the subject's axis
    patterns: list[str] = Field(default_factory=list)
    handoffs: list[int] = Field(default_factory=list)
    kuze: str | None = None  # the "what we would build" note
    caveat: str | None = None
    stamp: str | None = None
    source: str | None = (
        None  # a string-only row may cite the file that carries the string instead of a claim
    )


class ClaimCell(BaseModel):
    """One bank question's two judges. `status` says who answered and whether they agree; no answer is unanswered,
    never a guess."""

    status: Literal["agree", "judges_differ", "a_only", "b_only", "unanswered"]
    value: str | None = None
    a: str | None = None
    b: str | None = None
    p_a: float | None = None
    p_b: float | None = None
    conf_a: float | None = None
    conf_b: float | None = None


class ClaimTag(BaseModel):
    """A lens term both judges gave the same claim, with both confidences; `strong` needs both over the threshold."""

    lens: str
    term: str
    strong: bool = False
    p_a: float | None = None
    p_b: float | None = None


class ClaimReview(BaseModel):
    """The decision models' reading of one claim: a cell per bank question, lens tags where the judges agree, flags."""

    claim_id: str
    bank: str
    sonnet: str | None = None  # the assignment's block, when the claim has one
    cells: dict[str, ClaimCell] = Field(default_factory=dict)
    lens_tags: list[ClaimTag] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)


class Manifest(BaseModel):
    stage: str
    provider: str
    shard: str
    params_sha: str
    input_sha: str
    n_in: int = 0
    n_out: int = 0
    status: Literal["ok", "failed", "skipped"] = "ok"
    error: str | None = None


MODELS: dict[str, type[BaseModel]] = {
    m.__name__: m
    for m in (
        Seed,
        SourceDoc,
        Claim,
        Question,
        Verdict,
        Block,
        Assignment,
        DataSource,
        LineageEdge,
        Screen,
        Clip,
        Moment,
        Review,
        Decision,
        ClaimReview,
    )
}
