"""Serializable output metadata shared by conversation persistence and the public API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from herbie.rag import ABSTENTIONS, RagResult


class ContinuityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    media: tuple[str, ...]
    universes: tuple[str, ...]
    status: str
    explicit_filter: str | None


class CitationResponse(BaseModel):
    id: str
    title: str | None
    source_url: str
    revision_id: int | None
    continuity: str
    section: str | None
    license: str | None
    license_url: str | None
    attribution: str | None
    attribution_url: str | None
    chunk_id: str | None = None
    excerpt: str | None = None
    source_type: str | None = None


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    text: str
    kind: Literal["fact", "inference"]
    refs: tuple[str, ...]


class Segment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    basis: Literal["sourced", "general", "speculation", "conversation"]
    refs: tuple[str, ...]
    continuity: str | None


class EditorialImage(BaseModel):
    rights_status: Literal["licensed", "unknown"] = "licensed"
    provider: str | None = None
    asset_id: str | None = None
    entity: str | None = None
    continuity: str | None = None
    width: int | None = None
    height: int | None = None
    media_type: str | None = None
    url: str
    source_url: str
    caption: str
    attribution: str
    license: str
    license_url: str


class V2Details(BaseModel):
    schema_version: Literal[2] = 2
    segments: list[Segment]
    gaps: list[str]
    followups: list[str]
    focus: str | None
    coverage: Literal["conversation", "referenced", "mixed", "unverified"]
    provider: str
    model: str | None
    intent: str
    searches: list[str]
    inference_calls: int
    total_tokens: int | None
    retrieval_unavailable: bool
    clarification_choices: tuple[str, ...] = ()
    incomplete: bool = False
    depth: Literal["brief", "standard", "deep"] = "brief"
    illustration: EditorialImage | None = None
    illustrations: list[EditorialImage] = Field(default_factory=list)


ChatStatus = Literal[
    "conversation",
    "supported",
    "partial",
    "insufficient",
    "ambiguous",
    "conflicting",
    "speculative",
    "out_of_domain",
    "clarification_needed",
]


class AssistantResponse(BaseModel):
    status: ChatStatus
    continuity: ContinuityResponse | None = None
    clarification: str | None = None
    abstained: bool = False
    claims: list[ClaimResponse] = Field(default_factory=list)
    citations: list[CitationResponse] = Field(default_factory=list)
    unanswered: tuple[str, ...] = ()
    v2: V2Details | None = None

    @classmethod
    def from_rag(cls, rag: RagResult) -> "AssistantResponse":
        return cls(
            status=rag.status,
            continuity=ContinuityResponse.model_validate(rag.retrieval.continuity),
            clarification=rag.answer if rag.status == "ambiguous" else None,
            abstained=rag.status in ABSTENTIONS,
            claims=[ClaimResponse.model_validate(claim) for claim in rag.claims],
            citations=[
                CitationResponse(
                    id=key,
                    title=passage.provenance.get("title"),
                    source_url=passage.source_url,
                    revision_id=passage.revision_id,
                    continuity=passage.continuity,
                    section=passage.provenance.get("section"),
                    license=passage.provenance.get("license"),
                    license_url=passage.provenance.get("license_url"),
                    attribution=passage.provenance.get("attribution"),
                    attribution_url=passage.provenance.get("attribution_url"),
                )
                for key, passage in rag.citations.items()
            ],
            unanswered=rag.unanswered,
        )

    @classmethod
    def needs_clarification(cls, text: str) -> "AssistantResponse":
        return cls(status="clarification_needed", clarification=text, abstained=True)
