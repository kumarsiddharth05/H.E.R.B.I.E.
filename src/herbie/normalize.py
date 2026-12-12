"""Deterministic, source-bound normalization and passage construction."""

import re
import unicodedata
from bisect import bisect_left, bisect_right

from herbie.records import (
    CHUNK_SCHEMA_VERSION,
    CanonicalEntity,
    Continuity,
    KnowledgeChunk,
    SourceDocument,
    WikidataIdentity,
    canonical_json,
    sha256,
)

TOKEN = re.compile(r"\w+|[^\w\s]")
MIN_TOKENS = 180
TARGET_TOKENS = 200
MAX_TOKENS = 220
OVERLAP_TOKENS = 35
SCOPE_MARKERS = (
    ("marvel_comics", re.compile(r"\bMarvel Comics\b", re.IGNORECASE)),
    ("mcu", re.compile(r"\b(?:Marvel Cinematic Universe|MCU)\b", re.IGNORECASE)),
    (
        "other_adaptation",
        re.compile(
            r"\b(?:Sony[’']s Spider-Man Universe|Sam Raimi[’']s Spider-Man trilogy|"
            r"Insomniac Games[’'] Spider-Man)\b",
            re.IGNORECASE,
        ),
    ),
)
CHARACTER_DESCRIPTION = re.compile(
    r"^[^.!?\n]+?\bis (?:an?|the) (?:fictional )?"
    r"(?:supervillain|superhero|character) (?:appearing|featured|in)\b",
    re.IGNORECASE,
)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def coverage(text: str) -> tuple[Continuity, dict[str, tuple[str, ...]]]:
    evidence = {}
    for name, pattern in SCOPE_MARKERS:
        hits = tuple(dict.fromkeys(match.group() for match in pattern.finditer(text)))
        if hits:
            evidence[name] = hits
    if len(evidence) > 1:
        return "mixed", evidence
    return next(iter(evidence), "unresolved"), evidence


def make_entity(
    source: SourceDocument, text: str, wikidata: WikidataIdentity | None
) -> CanonicalEntity:
    aliases: dict[str, str] = {}
    if wikidata:
        for value in (wikidata.label, *wikidata.aliases):
            if value and value.casefold() != source.title.casefold():
                aliases.setdefault(value.casefold(), value)
    description = CHARACTER_DESCRIPTION.match(text)
    if wikidata and "Q95074" in wikidata.instance_of:
        kind_evidence = "Wikidata P31: Q95074"
    else:
        kind_evidence = description.group() if description else None
    return CanonicalEntity(
        entity_id=f"wikidata:{wikidata.qid}" if wikidata else f"wikipedia:{source.document_id}",
        document_id=source.document_id,
        title=source.title,
        aliases=tuple(aliases[key] for key in sorted(aliases)),
        kind="character" if kind_evidence else "unresolved",
        kind_evidence=kind_evidence,
        source_coverage=coverage(text)[0],
        wikidata=wikidata,
    )


def make_chunks(
    source: SourceDocument, entity_id: str, text: str, *, section_ordinal: int | None = None
) -> list[KnowledgeChunk]:
    tokens = list(TOKEN.finditer(text))
    ends = [token.end() for token in tokens]
    paragraphs = sorted({bisect_right(ends, line.start()) for line in re.finditer(r"\n+", text)})
    chunks = []
    start = 0
    while start < len(tokens):
        if len(tokens) - start <= MAX_TOKENS:
            end = len(tokens)
        else:
            first = bisect_left(paragraphs, start + MIN_TOKENS)
            last = bisect_right(paragraphs, start + MAX_TOKENS)
            target = start + TARGET_TOKENS
            end = min(
                paragraphs[first:last], key=lambda boundary: abs(boundary - target), default=target
            )
        first_char, last_char = tokens[start].start(), ends[end - 1]
        passage = text[first_char:last_char]
        digest = sha256(passage)
        chunk_id = sha256(
            canonical_json(
                [
                    CHUNK_SCHEMA_VERSION,
                    source.document_id,
                    source.revision_id,
                    source.content_hash,
                    first_char,
                    last_char,
                    digest,
                    *([] if section_ordinal is None else [section_ordinal]),
                ]
            )
        )
        scope, evidence = coverage(
            passage if section_ordinal is None else f"{source.section or ''} {passage}"
        )
        chunks.append(
            KnowledgeChunk(
                chunk_id=chunk_id,
                entity_id=entity_id,
                text=passage,
                content_hash=digest,
                estimated_tokens=end - start,
                continuity=scope,
                continuity_evidence=evidence,
                provenance={
                    "document_id": source.document_id,
                    "title": source.title,
                    "source_url": source.source_url,
                    "revision_id": source.revision_id,
                    "revision_url": source.revision_url,
                    "source_content_hash": source.content_hash,
                    "retrieved_at": source.retrieved_at,
                    "source_type": source.source_type,
                    "extraction_scope": source.extraction_scope,
                    "section": source.section,
                    "attribution": source.attribution,
                    "attribution_url": source.attribution_url,
                    "license": source.license,
                    "license_url": source.license_url,
                    "normalized_start": first_char,
                    "normalized_end": last_char,
                },
            )
        )
        if end == len(tokens):
            break
        start = end - OVERLAP_TOKENS
    return chunks
