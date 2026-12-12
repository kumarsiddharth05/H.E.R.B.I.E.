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


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    text: str
    kind: Literal["fact", "inference"]
    refs: tuple[str, ...]


ChatStatus = Literal[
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
