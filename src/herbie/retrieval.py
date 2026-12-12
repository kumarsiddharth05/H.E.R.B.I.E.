"""Read-only candidate retrieval, provenance checks and passage selection."""

import math
from dataclasses import dataclass, field

from herbie.index_corpus import point_id
from herbie.query_resolution import (
    WORDS,
    Continuity,
    Identity,
    Mention,
    continuity,
    normalize,
    resolve,
)
from herbie.records import sha256
from herbie.vector_store import CloudError, Fusion, SearchHit, SearchMode, VectorReader


@dataclass(frozen=True)
class Passage:
    chunk_id: str
    entity_id: str
    content: str
    score: float
    provider_rank: int
    rank: int
    continuity: str
    source_url: str
    revision_id: int | None
    provenance: dict


@dataclass
class RetrievalResult:
    original_query: str
    normalized_query: str
    search_query: str
    resolved_entities: tuple[Identity, ...]
    mentions: tuple[Mention, ...]
    continuity: Continuity
    metadata_filter: str | None
    mode: SearchMode
    fusion: Fusion | None
    status: str = "empty"
    passages: list[Passage] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    schema_version: int = 1


def grams(text: str) -> set[tuple[str, ...]]:
    words = WORDS.findall(text.casefold())
    return {tuple(words[start : start + 5]) for start in range(len(words) - 4)}


def is_duplicate(candidate: Passage, selected: list[Passage]) -> bool:
    scoped = (
        other
        for other in selected
        if (other.provenance["document_id"], other.revision_id, other.provenance.get("section"))
        == (
            candidate.provenance["document_id"],
            candidate.revision_id,
            candidate.provenance.get("section"),
        )
    )
    for other in scoped:
        if candidate.content == other.content:
            return True
        left, right = grams(candidate.content), grams(other.content)
        if left and right and len(left & right) / len(left | right) >= 0.86:
            return True
    return False


def passage(hit: SearchHit, provider_rank: int, rank: int) -> Passage:
    record, content = hit.metadata, hit.text
    if not isinstance(record, dict) or not isinstance(content, str) or not content.strip():
        raise CloudError("Malformed vector record: missing passage content or metadata")
    provenance = record.get("provenance")
    chunk = record.get("chunk_id")
    revision_id = record.get("revision_id")
    if (
        not isinstance(chunk, str)
        or hit.point_id != point_id(chunk)
        or record.get("content_hash") != sha256(content)
        or not isinstance(provenance, dict)
        or not isinstance(provenance.get("document_id"), str)
        or provenance["document_id"] != record.get("document_id")
        or not isinstance(provenance.get("source_url"), str)
        or provenance["source_url"] != record.get("source_url")
        or provenance.get("revision_id") != revision_id
        or (revision_id is not None and type(revision_id) is not int)
        or not isinstance(record.get("entity_id"), str)
        or record.get("continuity")
        not in ("mcu", "marvel_comics", "other_adaptation", "mixed", "unresolved")
        or type(hit.score) not in (int, float)
        or not math.isfinite(hit.score)
    ):
        raise CloudError("Malformed vector record: invalid identity, score or provenance")
    return Passage(
        chunk,
        record["entity_id"],
        content,
        hit.score,
        provider_rank,
        rank,
        record["continuity"],
        provenance["source_url"],
        revision_id,
        provenance,
    )


def prepare(
    names: dict[tuple[str, ...], tuple[Identity, ...]],
    query: str,
    *,
    requested: str | None = None,
    mode: SearchMode = "hybrid",
    fusion: Fusion = "rrf",
) -> RetrievalResult:
    normalized = normalize(query)
    mentions = resolve(normalized, names)
    scope = continuity(normalized, requested)
    found = {m.candidates[0].entity_id: m.candidates[0] for m in mentions if m.status == "resolved"}
    ambiguous = any(m.status == "ambiguous" for m in mentions)
    qualified = any(m.status == "qualified_unresolved" for m in mentions)
    warnings = []
    if ambiguous:
        warnings.append("Some names match multiple registry identities.")
    if qualified:
        warnings.append("The registry does not establish the explicitly named variant.")
    if not found and not ambiguous and not qualified:
        warnings.append("No identities matched the local registry.")
    if scope.universes:
        warnings.append("Exact universe membership is unavailable in the indexed metadata.")
    if scope.status == "multiple":
        warnings.append("The query refers to multiple continuity contexts.")
    medium = scope.explicit_filter
    if (
        medium is None
        and not ambiguous
        and not qualified
        and not scope.universes
        and len(scope.media) == 1
    ):
        medium = scope.media[0]
    metadata_filter = None
    if medium in ("mcu", "marvel_comics", "other_adaptation"):
        metadata_filter = f"(continuity = '{medium}' OR continuity = 'mixed')"
        if scope.explicit_filter and scope.media and medium not in scope.media:
            warnings.append("The explicit filter differs from the query's detected medium.")
    expansions = []
    for mention in mentions:
        if mention.status == "resolved":
            candidate = mention.candidates[0]
            title = candidate.title.split(" (", 1)[0]
            if title.casefold() not in normalized.casefold() and title not in expansions:
                expansions.append(title)
    search_query = " ".join((normalized, *expansions))
    if len(search_query.encode()) > 8191:
        search_query = normalized
        warnings.append("Alias expansion exceeded the hosted input guard and was skipped.")
    return RetrievalResult(
        query,
        normalized,
        search_query,
        tuple(found.values()),
        mentions,
        scope,
        metadata_filter,
        mode,
        fusion if mode == "hybrid" else None,
        warnings=warnings,
    )


def retrieve(
    store: VectorReader, result: RetrievalResult, *, candidates: int = 20, limit: int = 6
) -> RetrievalResult:
    selected = []
    seen = set()
    try:
        hits = store.search(
            result.search_query,
            filter_expression=result.metadata_filter or "",
            top_k=candidates,
            mode=result.mode,
            fusion=result.fusion or "rrf",
        )
        if not isinstance(hits, list) or not all(isinstance(hit, SearchHit) for hit in hits):
            raise CloudError("Malformed search result")
        for raw_rank, hit in enumerate(hits, start=1):
            item = passage(hit, raw_rank, len(selected) + 1)
            if item.chunk_id in seen:
                continue
            seen.add(item.chunk_id)
            target = result.continuity.explicit_filter
            if target and target.startswith("Earth-"):
                if target not in continuity(item.content, None).universes:
                    continue
            if not is_duplicate(item, selected):
                selected.append(item)
    except CloudError as exc:
        result.status = "technical_failure"
        result.error = str(exc)
        return result
    result.passages = selected[:limit]
    result.status = "ok" if result.passages else "empty"
    if result.continuity.explicit_filter and result.continuity.explicit_filter.startswith("Earth-"):
        result.warnings.append(
            "The explicit universe filter matches literal passage mentions only."
        )
    return result
