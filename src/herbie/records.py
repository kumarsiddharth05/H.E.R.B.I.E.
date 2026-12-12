"""Versioned records and validation at the acquisition/ingestion boundary."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from herbie.wikipedia import LICENSE, LICENSE_URL

SOURCE_SCHEMA_VERSION = 1
ENTITY_SCHEMA_VERSION = 1
CHUNK_SCHEMA_VERSION = 1
PAGE_ID = re.compile(r"en\.wikipedia\.org:[1-9][0-9]*")
Continuity = Literal["marvel_comics", "mcu", "other_adaptation", "mixed", "unresolved"]


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class SourceSection:
    path: tuple[str, ...]
    text: str
    content_hash: str


@dataclass(frozen=True)
class SourceDocument:
    document_id: str
    title: str
    source_url: str
    revision_id: int | None
    revision_url: str | None
    source_type: str
    license: str
    license_url: str
    attribution: str
    attribution_url: str
    retrieved_at: str
    text: str
    content_hash: str
    extraction_scope: str = "lead"
    section: str | None = None
    schema_version: int = SOURCE_SCHEMA_VERSION
    sections: tuple[SourceSection, ...] = ()

    def fingerprint(self) -> str:
        record = asdict(self)
        del record["retrieved_at"]
        if not self.sections:
            del record["sections"]
        return sha256(canonical_json(record))


@dataclass(frozen=True)
class WikidataIdentity:
    qid: str
    revision_id: int | None
    canonical_url: str
    wikipedia_title: str
    label: str | None
    aliases: tuple[str, ...]
    instance_of: tuple[str, ...]
    license: str = "CC0-1.0"
    license_url: str = "https://creativecommons.org/publicdomain/zero/1.0/"


@dataclass(frozen=True)
class CanonicalEntity:
    entity_id: str
    document_id: str
    title: str
    aliases: tuple[str, ...]
    kind: Literal["character", "unresolved"]
    kind_evidence: str | None
    source_coverage: Continuity
    wikidata: WikidataIdentity | None
    schema_version: int = ENTITY_SCHEMA_VERSION


@dataclass(frozen=True)
class KnowledgeChunk:
    chunk_id: str
    entity_id: str
    text: str
    content_hash: str
    estimated_tokens: int
    continuity: Continuity
    continuity_evidence: dict[str, tuple[str, ...]]
    provenance: dict
    schema_version: int = CHUNK_SCHEMA_VERSION


def wikipedia_url(value: object) -> bool:
    if not isinstance(value, str) or any(character.isspace() for character in value):
        return False
    try:
        url = urlsplit(value)
    except ValueError:
        return False
    return url.scheme == "https" and url.netloc == "en.wikipedia.org"


def parse_document(raw: object) -> SourceDocument:
    if not isinstance(raw, dict):
        raise ValueError("source record must be an object")
    columns = {field.name for field in fields(SourceDocument)}
    if raw.keys() - columns:
        raise ValueError("unknown fields in source record")
    parts = raw.get("sections", [])
    if not isinstance(parts, (list, tuple)) or len(parts) > 512:
        raise ValueError("invalid source section list")
    sections = []
    for part in parts:
        if (
            not isinstance(part, dict)
            or set(part) != {"path", "text", "content_hash"}
            or not isinstance(part["path"], (list, tuple))
            or not all(isinstance(name, str) and name.strip() for name in part["path"])
            or not isinstance(part["text"], str)
            or not part["text"].strip()
            or sha256(part["text"]) != part["content_hash"]
        ):
            raise ValueError("invalid source section")
        sections.append(SourceSection(tuple(part["path"]), part["text"], part["content_hash"]))
    if sections and (
        raw.get("extraction_scope") != "full_article"
        or raw.get("text") != "\n\n".join(part.text for part in sections)
    ):
        raise ValueError("section prose does not match the complete source record")
    try:
        doc = SourceDocument(
            **(
                {"revision_id": None, "revision_url": None}
                | raw
                | {
                    "sections": tuple(sections),
                }
            )
        )
    except TypeError as exc:
        raise ValueError("missing required source fields") from exc
    required = (
        doc.document_id,
        doc.title,
        doc.attribution,
        doc.text,
        doc.content_hash,
        doc.retrieved_at,
    )
    if not all(isinstance(value, str) and value.strip() for value in required):
        raise ValueError("required source text fields must be nonempty strings")
    if (
        type(doc.schema_version) is not int
        or doc.schema_version != SOURCE_SCHEMA_VERSION
        or not PAGE_ID.fullmatch(doc.document_id)
        or doc.source_type != "wikipedia_article"
        or (doc.license, doc.license_url) != (LICENSE, LICENSE_URL)
        or not wikipedia_url(doc.source_url)
        or not wikipedia_url(doc.attribution_url)
    ):
        raise ValueError("unsupported source schema, identity, license, or URL")
    if doc.revision_id is not None and (type(doc.revision_id) is not int or doc.revision_id < 1):
        raise ValueError("invalid source revision identifier")
    if doc.revision_url is not None and not wikipedia_url(doc.revision_url):
        raise ValueError("invalid source revision URL")
    if doc.extraction_scope not in ("lead", "section", "full_article", "unknown"):
        raise ValueError("unsupported extraction scope")
    if doc.section is not None and (not isinstance(doc.section, str) or not doc.section.strip()):
        raise ValueError("section must be null or a nonempty string")
    if datetime.fromisoformat(doc.retrieved_at).utcoffset() is None:
        raise ValueError("retrieval timestamp needs a time zone")
    if sha256(doc.text) != doc.content_hash:
        raise ValueError("source text hash mismatch")
    return doc


def load_snapshot(path: Path) -> dict[str, SourceDocument]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(payload, dict)
        or type(payload.get("schema_version")) is not int
        or payload["schema_version"] != SOURCE_SCHEMA_VERSION
        or not isinstance(payload.get("documents"), list)
    ):
        raise ValueError("unsupported source snapshot schema")
    documents: dict[str, SourceDocument] = {}
    for index, raw in enumerate(payload["documents"], start=1):
        try:
            document = parse_document(raw)
            previous = documents.setdefault(document.document_id, document)
            if document.fingerprint() != previous.fingerprint():
                raise ValueError("conflicting versions of the same document")
        except ValueError as exc:
            raise ValueError(f"source record {index}: {exc}") from exc
    return documents
