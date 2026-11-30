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
    )
}
