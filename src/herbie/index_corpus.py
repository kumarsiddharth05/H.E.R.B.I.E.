"""Read authoritative chunk records and validate the hosted model input."""

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import NAMESPACE_OID, uuid4, uuid5

from herbie.ingestion import APPLICATION_ID, DATABASE_VERSION
from herbie.records import CHUNK_SCHEMA_VERSION, sha256

if TYPE_CHECKING:
    from tokenizers import Tokenizer

DENSE_MODEL = "sentence-transformers/all-minilm-l6-v2"
SPARSE_MODEL = "qdrant/bm25"
DENSE_DIMENSION = 384
DENSE_TOKEN_LIMIT = 256
UPSTASH_TOKEN_LIMIT = 8191
TOKENIZER_HASH = "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"
INDEX_SCHEMA_VERSION = 1
POINT_NAMESPACE = uuid5(NAMESPACE_OID, "herbie:index:point:v1")
HEX_HASH = re.compile(r"[a-f0-9]{64}")


@dataclass(frozen=True)
class IndexInput:
    points: dict[str, dict]
    token_min: int | None
    token_max: int | None


def point_id(chunk_id: str) -> str:
    return str(uuid5(POINT_NAMESPACE, chunk_id))


def model_tokenizer() -> "Tokenizer":
    from tokenizers import Tokenizer

    raw = files("herbie").joinpath("assets", "minilm-tokenizer.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != TOKENIZER_HASH:
        raise ValueError("MiniLM tokenizer asset failed its integrity check")
    tokenizer = Tokenizer.from_str(raw.decode("utf-8"))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


def read_inputs(db: sqlite3.Connection, owner: str | None, provider: str) -> IndexInput:
    tokenizer = model_tokenizer() if provider == "qdrant" else None
    limit = DENSE_TOKEN_LIMIT if tokenizer is not None else UPSTASH_TOKEN_LIMIT
    points = {}
    estimates = []
    oversize = []
    rows = db.execute(
        """SELECT chunks.chunk_id, chunks.document_id, entities.entity_id, chunks.record
           FROM chunks LEFT JOIN entities USING (document_id) ORDER BY chunks.chunk_id"""
    )
    for chunk_id, document_id, entity_id, raw in rows:
        record = json.loads(raw)
        provenance = record["provenance"]
        text = record["text"]
        if (
            record["schema_version"] != CHUNK_SCHEMA_VERSION
            or not HEX_HASH.fullmatch(chunk_id)
            or record["chunk_id"] != chunk_id
            or provenance["document_id"] != document_id
            or not entity_id
            or record["entity_id"] != entity_id
            or not text.strip()
            or sha256(text) != record["content_hash"]
        ):
            raise ValueError(f"invalid SQLite chunk record: {chunk_id}")
        count = len(tokenizer.encode(text).ids) if tokenizer is not None else len(text.encode())
        if count > limit:
            oversize.append((chunk_id, count))
        estimates.append(count)
        points[point_id(chunk_id)] = {
            **record,
            "document_id": document_id,
            "revision_id": provenance["revision_id"],
            "source_url": provenance["source_url"],
            ("dense_input_tokens" if tokenizer is not None else "dense_input_bytes"): count,
            "index_schema_version": INDEX_SCHEMA_VERSION,
            "corpus_id": owner,
        }
    if oversize:
        sample = ", ".join(f"{key} ({count})" for key, count in oversize[:3])
        policy = f"{limit}-token MiniLM limit" if tokenizer else f"{limit}-byte Upstash guard"
        raise ValueError(
            f"{len(oversize)} chunks exceed the {policy}. "
            f"re-chunk through the authoritative corpus before syncing: {sample}"
        )
    return IndexInput(points, min(estimates, default=None), max(estimates, default=None))


def corpus_id(db: sqlite3.Connection, *, create: bool) -> str | None:
    if create:
        db.execute(
            "CREATE TABLE IF NOT EXISTS herbie_index_owner ("
            "singleton INTEGER PRIMARY KEY CHECK (singleton = 1), corpus_id TEXT NOT NULL)"
        )
        db.execute("INSERT OR IGNORE INTO herbie_index_owner VALUES (1, ?)", (str(uuid4()),))
    elif not db.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'herbie_index_owner'"
    ).fetchone():
        return None
    row = db.execute("SELECT corpus_id FROM herbie_index_owner WHERE singleton = 1").fetchone()
    return row[0] if row else None


@contextmanager
def open_corpus(path: Path, *, write: bool = False, provider: str = "qdrant"):
    mode = "rw" if write else "ro"
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True, timeout=10)
    try:
        with db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            app = db.execute("PRAGMA application_id").fetchone()[0]
            if (app, version) != (APPLICATION_ID, DATABASE_VERSION):
                raise ValueError("not a supported H.E.R.B.I.E. ingestion database")
            if write:
                # Commit the ownership ID before cloud work so it survives interrupted creation.
                db.execute("BEGIN IMMEDIATE")
                owner = corpus_id(db, create=True)
                db.commit()
                db.execute("BEGIN IMMEDIATE")
            else:
                db.execute("BEGIN")
                owner = corpus_id(db, create=False)
            yield read_inputs(db, owner, provider), owner
    finally:
        db.close()
