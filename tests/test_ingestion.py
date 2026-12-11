import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, replace
from email.message import Message
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest

from herbie import ingest_cli, wikipedia
from herbie.ingestion import ingest
from herbie.normalize import TOKEN, coverage, make_chunks, make_entity, normalize_text
from herbie.records import SourceDocument, load_snapshot, sha256
from herbie.wikidata import fetch_entities, parse_entities
from herbie.wikipedia import AcquisitionError


def document(page=1, title="Spider-Man", text="Spider-Man is a superhero in Marvel Comics."):
    return SourceDocument(
        document_id=f"en.wikipedia.org:{page}",
        title=title,
        source_url=f"https://en.wikipedia.org/?curid={page}",
        revision_id=123,
        revision_url="https://en.wikipedia.org/w/index.php?oldid=123",
        source_type="wikipedia_article",
        license=wikipedia.LICENSE,
        license_url=wikipedia.LICENSE_URL,
        attribution="English Wikipedia contributors",
        attribution_url=f"https://en.wikipedia.org/?curid={page}",
        retrieved_at="2026-01-01T10:00:00+00:00",
        text=text,
        content_hash=sha256(text),
    )


def write_snapshot(path, records):
    path.write_text(json.dumps({"schema_version": 1, "documents": records}), encoding="utf-8")


def rows(path):
    with closing(sqlite3.connect(path)) as db:
        return {
            table: db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in ("documents", "entities", "chunks")
        }


def wikidata_record(qid, title, aliases):
    return {
        "id": qid,
        "lastrevid": 99,
        "sitelinks": {"enwiki": {"title": title}},
        "labels": {"en": {"value": "Spider-Man"}},
        "aliases": {"en": [{"value": alias} for alias in aliases]},
        "claims": {
            "P31": [
                {
                    "rank": "normal",
                    "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": "Q95074"}}},
                },
                {
                    "rank": "deprecated",
                    "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": "Q1"}}},
                },
                {"rank": "normal", "mainsnak": {"snaktype": "novalue"}},
            ]
        },
    }


def test_wikidata_requires_exact_sitelink_and_preserves_alias_evidence(monkeypatch):
    payload = {
        "entities": {
            "Q10": wikidata_record("Q10", "Spider-Man", ["Peter Parker", "PETER PARKER"]),
            "Q11": wikidata_record("Q11", "Spider-Man (film)", ["Spider-Man", "Peter Parker"]),
        }
    }
    stream = BytesIO(json.dumps(payload).encode())
    stream.headers = Message()

    def mock_open(request, *, timeout):
        assert timeout == 2
        parsed = urlsplit(request.full_url)
        assert parsed.netloc == "www.wikidata.org"
        assert parse_qs(parsed.query)["sitefilter"] == ["enwiki"]
        assert "https://example.org/" in request.get_header("User-agent")
        return stream

    monkeypatch.setattr(wikipedia, "urlopen", mock_open)
    matched = fetch_entities({"Spider-Man"}, "https://example.org/", 2, 0)
    assert list(matched) == ["Spider-Man"]
    entity = make_entity(document(), document().text, matched["Spider-Man"])
    assert entity.entity_id == "wikidata:Q10"
    assert [alias.casefold() for alias in entity.aliases] == ["peter parker"]
    assert entity.kind == "character"
    assert entity.wikidata.revision_id == 99
    assert entity.wikidata.license == "CC0-1.0"
    assert entity.wikidata.instance_of == ("Q95074",)
    film = document(2, "Spider-Man (film)")
    assert make_entity(film, film.text, matched.get(film.title)).entity_id != entity.entity_id


def test_ambiguous_wikidata_response_is_rejected():
    payload = {"entities": {qid: wikidata_record(qid, "Thor", []) for qid in ("Q1", "Q2")}}
    with pytest.raises(AcquisitionError, match="Malformed Wikidata"):
        parse_entities(payload, {"Thor"})


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A Marvel Comics story.", "marvel_comics"),
        ("Peter Parker appears in the Marvel Cinematic Universe.", "mcu"),
        ("A role in Sam Raimi’s Spider-Man trilogy.", "other_adaptation"),
        ("The MCU version differs from the Marvel Comics character.", "mixed"),
        ("Peter Parker is a photographer and Spider-Man.", "unresolved"),
        ("Thor encounters a variant from Earth-616.", "unresolved"),
    ],
)
def test_scope_requires_explicit_evidence(text, expected):
    scope, evidence = coverage(text)
    assert scope == expected
    assert bool(evidence) == (expected != "unresolved")
    assert all(match in text for phrases in evidence.values() for match in phrases)


def test_normalization_and_chunk_boundaries():
    paragraphs = [
        " ".join(f"word{paragraph}_{index}" for index in range(size))
        for paragraph, size in enumerate((192, 162, 190))
    ]
    raw = "\r\n\r\n".join(paragraphs) + "\r\n  Cafe\u0301\t—  dialogue."
    source = replace(document(text=raw), section="History", extraction_scope="section")
    normalized = normalize_text(raw)
    assert normalized.endswith("Café — dialogue.")
    assert normalized.count("\n\n") == 2
    chunks = make_chunks(source, "entity", normalized)
    assert [chunk.estimated_tokens for chunk in chunks] == [192, 197, 200, 64]
    assert chunks[0].text == paragraphs[0]
    for previous, following in zip(chunks, chunks[1:], strict=False):
        assert previous.text.split()[-35:] == following.text.split()[:35]
    for chunk in chunks:
        provenance = chunk.provenance
        assert (
            chunk.text == normalized[provenance["normalized_start"] : provenance["normalized_end"]]
        )
        assert chunk.content_hash == sha256(chunk.text)
        assert provenance["section"] == "History"
    assert chunks == make_chunks(source, "entity", normalized)


def test_loads_legacy_documents_with_unknown_revision(tmp_path):
    raw = asdict(document())
    for field in ("section", "schema_version", "extraction_scope", "revision_id", "revision_url"):
        del raw[field]
    path = tmp_path / "input.json"
    write_snapshot(path, [raw, raw | {"retrieved_at": "2026-01-02T10:00:00+00:00"}])
    (doc,) = load_snapshot(path).values()
    assert doc.revision_id is doc.revision_url is doc.section is None
    assert doc.extraction_scope == "lead"


@pytest.mark.parametrize(
    "overrides",
    [
        {"schema_version": True},
        {"content_hash": "invalid"},
        {"source_url": "https://en.wikipedia.org@other.example/"},
        {"license": "unknown"},
        {"retrieved_at": "2026-01-01T10:00:00"},
        {"section": ["History"]},
    ],
)
def test_rejects_malformed_source(tmp_path, overrides):
    path = tmp_path / "input.json"
    write_snapshot(path, [asdict(document()) | overrides])
    with pytest.raises(ValueError, match="source record 1"):
        load_snapshot(path)


def test_rejects_conflicting_duplicate_versions(tmp_path):
    path = tmp_path / "input.json"
    source = document()
    write_snapshot(path, [asdict(source), asdict(replace(source, revision_id=124))])
    with pytest.raises(ValueError, match="conflicting versions"):
        load_snapshot(path)


def test_incremental_revision_change_and_idempotence(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    original = document()
    initial = ingest(db, {original.document_id: original}, {})
    assert (initial.new, initial.documents, initial.entities, initial.chunks) == (1, 1, 1, 1)
    before = rows(db)
    repeated = replace(original, retrieved_at="2026-01-02T10:00:00+00:00")
    assert ingest(db, {repeated.document_id: repeated}, {}).unchanged == 1
    assert rows(db) == before

    changed = replace(original, revision_id=124, revision_url=None)
    assert ingest(db, {changed.document_id: changed}, {}).modified == 1
    after = rows(db)
    old_chunk, new_chunk = (json.loads(records["chunks"][0][-1]) for records in (before, after))
    assert old_chunk["content_hash"] == new_chunk["content_hash"]
    assert old_chunk["chunk_id"] != new_chunk["chunk_id"]
    assert new_chunk["provenance"]["revision_id"] == 124
    assert len(after["chunks"]) == 1


def test_duplicate_text_keeps_distinct_sources_and_prunes_atomically(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    first = document()
    second = document(2, "Another article")
    assert ingest(db, {first.document_id: first, second.document_id: second}, {}).new == 2
    chunks = [json.loads(row[-1]) for row in rows(db)["chunks"]]
    assert len({chunk["chunk_id"] for chunk in chunks}) == 2
    assert len({chunk["content_hash"] for chunk in chunks}) == 1
    assert ingest(db, {first.document_id: first}, {}).documents == 2
    result = ingest(db, {first.document_id: first}, {}, prune=True)
    assert (result.removed, result.unchanged, result.entities, result.chunks) == (1, 1, 1, 1)


def test_enrichment_updates_entity_and_reuses_persisted_identity(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    original = document()
    sources = {original.document_id: original}
    ingest(db, sources, {})
    chunk_id = rows(db)["chunks"][0][0]
    wikidata = parse_entities(
        {"entities": {"Q10": wikidata_record("Q10", original.title, ["Peter Parker"])}},
        {original.title},
    )
    assert ingest(db, sources, wikidata).enrichment_updated == 1
    enriched = rows(db)
    assert enriched["entities"][0][0] == "wikidata:Q10"
    assert enriched["chunks"][0][0] == chunk_id
    assert ingest(db, sources, {}).unchanged == 1
    assert rows(db) == enriched


def test_failed_transaction_rolls_back_removals_and_insertions(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    original = document()
    ingest(db, {original.document_id: original}, {})
    before = rows(db)
    first, second = document(2, "Thor"), document(3, "Thor")
    with pytest.raises(sqlite3.IntegrityError):
        ingest(db, {first.document_id: first, second.document_id: second}, {}, prune=True)
    assert rows(db) == before


def test_cli_validates_source_and_gets_recoverable_error(tmp_path, capsys):
    path = tmp_path / "input.json"
    db = tmp_path / "knowledge.sqlite"
    source = document()
    write_snapshot(path, [asdict(source)])
    assert ingest_cli.main(["--input", str(path), "--db", str(db)]) == 0
    assert json.loads(capsys.readouterr().out)["new"] == 1
    before = rows(db)
    path.write_text("broken json", encoding="utf-8")
    assert ingest_cli.main(["--input", str(path), "--db", str(db), "--prune"]) == 1
    assert "Ingestion failed" in capsys.readouterr().err
    assert rows(db) == before


def test_chunk_estimate_counts_word_runs_and_punctuation_not_model_tokens():
    assert TOKEN.findall("uncharacteristically-long café.") == [
        "uncharacteristically",
        "-",
        "long",
        "café",
        ".",
    ]
    assert len(TOKEN.findall("antidisestablishmentarianism" * 20)) == 1


def test_incremental_replacement_and_prune_leave_unrelated_chunks_intact(tmp_path):
    db = tmp_path / "corpus.sqlite"
    a = document(1, "First")
    b = document(2, "Second")
    c = document(3, "Third")
    ingest(db, {doc.document_id: doc for doc in (a, b, c)}, {})
    before = {row[1]: row for row in rows(db)["chunks"]}
    revised = replace(
        a, revision_id=124, revision_url=None, text="Updated.", content_hash=sha256("Updated.")
    )
    result = ingest(db, {doc.document_id: doc for doc in (revised, b)}, {}, prune=True)
    after = {row[1]: row for row in rows(db)["chunks"]}
    assert (result.modified, result.unchanged, result.removed) == (1, 1, 1)
    assert after[b.document_id] == before[b.document_id]
    assert a.document_id in after and after[a.document_id][0] != before[a.document_id][0]
    assert c.document_id not in after


def test_title_change_detaches_enrichment_until_new_exact_match(tmp_path):
    db = tmp_path / "corpus.sqlite"
    source = document()
    wikidata = parse_entities(
        {"entities": {"Q10": wikidata_record("Q10", source.title, ["Peter Parker"])}},
        {source.title},
    )
    ingest(db, {source.document_id: source}, wikidata)
    renamed = replace(source, title="Spider-Man (comics)")
    ingest(db, {renamed.document_id: renamed}, {})
    entity = json.loads(rows(db)["entities"][0][-1])
    assert entity["entity_id"] == f"wikipedia:{source.document_id}"
    assert entity["wikidata"] is None
