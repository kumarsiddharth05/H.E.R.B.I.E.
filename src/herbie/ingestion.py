"""Incremental SQLite ingestion with a single transaction per snapshot."""

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from herbie.normalize import make_chunks, make_entity, normalize_text
from herbie.records import SourceDocument, WikidataIdentity, canonical_json, parse_document

DATABASE_VERSION = 1
APPLICATION_ID = 0x48455242  # HERB
TABLES = (
    """CREATE TABLE documents (
         document_id TEXT PRIMARY KEY, title TEXT NOT NULL UNIQUE,
         fingerprint TEXT NOT NULL, record TEXT NOT NULL, wikidata TEXT
       )""",
    """CREATE TABLE entities (
         entity_id TEXT PRIMARY KEY,
         document_id TEXT NOT NULL UNIQUE REFERENCES documents ON DELETE CASCADE,
         record TEXT NOT NULL
       )""",
    """CREATE TABLE chunks (
         chunk_id TEXT PRIMARY KEY,
         document_id TEXT NOT NULL REFERENCES documents ON DELETE CASCADE,
         ordinal INTEGER NOT NULL,
         record TEXT NOT NULL,
         UNIQUE (document_id, ordinal)
       )""",
)


@dataclass
class IngestionResult:
    new: int = 0
    modified: int = 0
    unchanged: int = 0
    removed: int = 0
    enrichment_updated: int = 0
    documents: int = 0
    entities: int = 0
    chunks: int = 0


def initialize(db: sqlite3.Connection) -> None:
    application_id = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if (application_id, version) == (APPLICATION_ID, DATABASE_VERSION):
        return
    if application_id or version or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
        raise ValueError("database belongs to another application or schema version")
    for instruction in TABLES:
        db.execute(instruction)
    db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    db.execute(f"PRAGMA user_version = {DATABASE_VERSION}")


def ingest(
    output: Path,
    sources: dict[str, SourceDocument],
    wikidata: dict[str, WikidataIdentity],
    *,
    prune: bool = False,
) -> IngestionResult:
    output.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(output, timeout=10)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        initialize(db)
        existing = {
            document_id: (title, fingerprint, record, enrichment)
            for document_id, title, fingerprint, record, enrichment in db.execute(
                "SELECT document_id, title, fingerprint, record, wikidata FROM documents"
            )
        }
        removed = existing.keys() - sources.keys() if prune else set()
        result = IngestionResult(removed=len(removed))
        pending = []
        for document_id, source in sorted(sources.items()):
            old_title, old_hash, old_record, old_wikidata = existing.get(
                document_id, (None, None, None, None)
            )
            identity = wikidata.get(source.title)
            if identity is None and old_title == source.title and old_wikidata is not None:
                identity = WikidataIdentity(**json.loads(old_wikidata))
            enrichment = canonical_json(asdict(identity)) if identity else None
            fingerprint = source.fingerprint()
            if old_hash is None:
                result.new += 1
            elif fingerprint != old_hash:
                result.modified += 1
            elif enrichment != old_wikidata:
                result.enrichment_updated += 1
                source = parse_document(json.loads(old_record))
            else:
                result.unchanged += 1
                continue
            pending.append((source, fingerprint, identity, enrichment))

        replaced = {source.document_id for source, *_ in pending} & existing.keys()
        db.executemany(
            "DELETE FROM documents WHERE document_id = ?", ((key,) for key in removed | replaced)
        )
        for source, fingerprint, identity, enrichment in pending:
            write_document(db, source, fingerprint, identity, enrichment)

        result.documents = db.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        result.entities = db.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
        result.chunks = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return result


def write_document(
    db: sqlite3.Connection,
    source: SourceDocument,
    fingerprint: str,
    identity: WikidataIdentity | None,
    enrichment: str | None,
) -> None:
    text = normalize_text(source.text)
    entity = make_entity(source, text, identity)
    if source.sections:
        chunks = [
            chunk
            for ordinal, part in enumerate(source.sections)
            for chunk in make_chunks(
                replace(source, section=" › ".join(part.path) or None, extraction_scope="section"),
                entity.entity_id,
                normalize_text(part.text),
                section_ordinal=ordinal,
            )
        ]
    else:
        chunks = make_chunks(source, entity.entity_id, text)
    if not chunks:
        raise ValueError(f"document {source.document_id} has no usable normalized text")
    db.execute(
        "INSERT INTO documents VALUES (?, ?, ?, ?, ?)",
        (source.document_id, source.title, fingerprint, canonical_json(asdict(source)), enrichment),
    )
    db.execute(
        "INSERT INTO entities VALUES (?, ?, ?)",
        (entity.entity_id, source.document_id, canonical_json(asdict(entity))),
    )
    db.executemany(
        "INSERT INTO chunks VALUES (?, ?, ?, ?)",
        (
            (chunk.chunk_id, source.document_id, ordinal, canonical_json(asdict(chunk)))
            for ordinal, chunk in enumerate(chunks)
        ),
    )
