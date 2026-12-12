"""Typed tools over the current registry and validated, read-only corpus."""

from dataclasses import dataclass, replace

from herbie.query_resolution import MEDIUM, Continuity, Identity, Mention, continuity, resolve
from herbie.records import sha256
from herbie.retrieval import Passage, RetrievalResult, retrieve
from herbie.vector_store import VectorReader

Registry = dict[tuple[str, ...], tuple[Identity, ...]]


@dataclass(frozen=True)
class KnowledgeLookup:
    query: RetrievalResult
    candidates: int
    limit: int


@dataclass(frozen=True)
class SourceInspection:
    chunk_id: str
    document_id: str
    entity_id: str
    source_url: str
    revision_id: int | None
    continuity: str
    provider_rank: int
    content_hash: str


def resolve_entities(question: str, names: Registry) -> tuple[Mention, ...]:
    return resolve(question, names)


def resolve_continuity(question: str, requested: str | None = None) -> Continuity:
    return continuity(question, requested)


def lookup_knowledge(reader: VectorReader, lookup: KnowledgeLookup) -> RetrievalResult:
    query = lookup.query
    result = retrieve(
        reader,
        replace(query, passages=[], warnings=list(query.warnings), error=None),
        candidates=lookup.candidates,
        limit=lookup.candidates,
    )
    scope = query.continuity
    medium = scope.explicit_filter or (scope.media[0] if len(scope.media) == 1 else None)
    if result.status == "ok" and query.metadata_filter and medium in MEDIUM:
        valid = [p for p in result.passages if p.continuity in (medium, "mixed")]
        if len(valid) != len(result.passages):
            result.warnings.append("Excluded passages outside the requested continuity filter.")
            result.passages = valid
            result.status = "ok" if valid else "empty"
    result.passages = [replace(p, rank=i) for i, p in enumerate(result.passages[: lookup.limit], 1)]
    return result


def inspect_source(passage: Passage) -> SourceInspection:
    """Read provenance from an already validated passage without a network lookup."""
    return SourceInspection(
        passage.chunk_id,
        passage.provenance["document_id"],
        passage.entity_id,
        passage.source_url,
        passage.revision_id,
        passage.continuity,
        passage.provider_rank,
        sha256(passage.content),
    )
