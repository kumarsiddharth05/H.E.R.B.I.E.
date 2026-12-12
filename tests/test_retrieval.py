import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from herbie import search_cli
from herbie.index_corpus import point_id
from herbie.query_resolution import Identity, registry
from herbie.records import sha256
from herbie.retrieval import prepare, retrieve
from herbie.upstash_index import UpstashIndex, connect
from herbie.vector_store import CloudError, SearchHit

PETER = Identity("wikidata:Q79037", "Spider-Man", "character", "mixed")
DOOM = Identity("wikidata:Q430178", "Doctor Doom", "character", "marvel_comics")
WAR_A = Identity("wiki:1", "Secret Wars", "unresolved", "marvel_comics")
WAR_B = Identity("wiki:2", "Secret Wars (2015 comic book)", "unresolved", "marvel_comics")
NAMES = {
    ("peter", "parker"): (PETER,),
    ("spider", "man"): (PETER,),
    ("dr", "doom"): (DOOM,),
    ("secret", "wars"): (WAR_A, WAR_B),
}


def hit(key, text, *, document="doc", revision=1, score=0.5, scope="mixed"):
    url = "https://en.wikipedia.org/?curid=1"
    return SearchHit(
        point_id(key),
        score,
        {
            "chunk_id": key,
            "content_hash": sha256(text),
            "document_id": document,
            "source_url": url,
            "revision_id": revision,
            "entity_id": PETER.entity_id,
            "continuity": scope,
            "provenance": {
                "document_id": document,
                "source_url": url,
                "revision_id": revision,
                "license": "CC BY-SA 4.0",
                "attribution": "Wikipedia contributors",
            },
        },
        text,
    )


def test_normalization_and_multi_entity_alias_expansion():
    result = prepare(NAMES, "  Peter Parker,  Dr. Doom\n and #39 in Earth‑616? ")
    assert result.normalized_query == "Peter Parker, Dr. Doom and #39 in Earth‑616?"
    assert result.search_query.endswith("Spider-Man Doctor Doom")
    assert result.resolved_entities == (PETER, DOOM)
    assert result.continuity.universes == ("Earth-616",)
    assert result.metadata_filter is None


def test_ambiguous_identity_is_not_forced():
    result = prepare(NAMES, "Secret Wars in the MCU")
    assert not result.resolved_entities
    assert result.mentions[0].candidates == (WAR_A, WAR_B)
    assert result.mentions[0].status == "ambiguous"
    assert result.metadata_filter is None


def test_explicit_variant_is_not_resolved_as_unqualified_spider_man():
    result = prepare(NAMES, "How are Ultimate Spider-Man and Spider-Man 2099 portrayed?")
    assert not result.resolved_entities
    assert [mention.name for mention in result.mentions] == [
        "Ultimate Spider-Man",
        "Spider-Man 2099",
    ]
    assert all(mention.status == "qualified_unresolved" for mention in result.mentions)


def test_cross_media_and_exact_universe_resolution():
    result = prepare(NAMES, "Spider-Man in Marvel Comics and the MCU Earth-616")
    assert result.continuity.status == "multiple"
    assert result.continuity.media == ("mcu", "marvel_comics")
    assert result.metadata_filter is None
    result = prepare(NAMES, "Spider-Man in Earth-1610", requested="mcu")
    assert result.continuity.universes == ("Earth-1610",)
    assert result.metadata_filter == "(continuity = 'mcu' OR continuity = 'mixed')"


def test_query_config_reaches_read_only_provider_and_keeps_distinct_provenance():
    text = "The test passage contains several exact words describing the same event."

    def search(query, **kwargs):
        assert query == "Peter Parker in the MCU Spider-Man"
        assert kwargs == {
            "filter_expression": "(continuity = 'mcu' OR continuity = 'mixed')",
            "top_k": 20,
            "mode": "hybrid",
            "fusion": "dbsf",
        }
        return [hit("a", text), hit("b", text), hit("c", text, document="other")]

    result = retrieve(
        SimpleNamespace(search=search), prepare(NAMES, "Peter Parker in the MCU", fusion="dbsf")
    )
    assert result.status == "ok"
    assert [(p.chunk_id, p.provider_rank, p.rank) for p in result.passages] == [
        ("a", 1, 1),
        ("c", 3, 2),
    ]
    assert result.passages[0].provenance["license"] == "CC BY-SA 4.0"


def test_explicit_universe_filter_checks_literal_mentions():
    rows = [hit("a", "Narrative depicts Earth-1610."), hit("b", "Miles arrived on Earth-616.")]
    result = retrieve(
        SimpleNamespace(search=lambda *args, **kw: rows),
        prepare(NAMES, "Miles", requested="Earth-616"),
    )
    assert [p.chunk_id for p in result.passages] == ["b"]
    assert result.metadata_filter is None
    assert any("literal" in warning for warning in result.warnings)


@pytest.mark.parametrize("rows", [[], None, [SearchHit("bad", 0.5, {}, None)]])
def test_empty_result_and_malformed_response_are_distinct(rows):
    result = retrieve(SimpleNamespace(search=lambda *args, **kw: rows), prepare(NAMES, "Doom"))
    assert result.status == ("empty" if rows == [] else "technical_failure")
    assert not result.passages


@pytest.mark.parametrize("reason", ["HTTP 401", "HTTP 429", "connection failed or timed out"])
def test_technical_failure_returned_separately(reason):
    def failed(*args, **kwargs):
        raise CloudError(reason)

    result = retrieve(SimpleNamespace(search=failed), prepare(NAMES, "Doom"))
    assert result.status == "technical_failure" and result.error == reason


def test_cli_json_describes_read_failure(tmp_path, capsys):
    db = tmp_path / "missing.sqlite"
    assert search_cli.main(["--json", "--db", str(db), "Dr. Doom"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["schema_version"] == 1 and result["status"] == "technical_failure"
    assert not db.exists()


@pytest.mark.skipif(os.getenv("HERBIE_LIVE_SEARCH") != "1", reason="explicit live opt-in required")
@pytest.mark.parametrize(
    ("query", "requested", "expected"),
    [
        (
            "Who plays Spider-Man in the MCU?",
            None,
            "2ff54f82ef13a44827442d4d894c6a688dee31c1f528c6c3c57044c5ecef95a6",
        ),
        (
            "Who was integrated into Earth-616 from the Ultimate Universe?",
            "Earth-616",
            "20316c09f4a6b74aea18997ed88720ab20c903520c23ae401dabb5c6a6aae6e6",
        ),
    ],
)
def test_upstash_live_search_uses_read_only_namespace(query, requested, expected):
    owner, names = registry(Path("data/module2-smoke.sqlite"))
    with connect(15) as client:
        cloud = UpstashIndex(client, 1)
        cloud.ensure_collection(owner, create=False)
        result = retrieve(cloud, prepare(names, query, requested=requested))
    assert result.status == "ok" and result.passages
    if requested:
        assert all("Earth-616" in item.content for item in result.passages)
    else:
        assert all(item.continuity in {"mcu", "mixed"} for item in result.passages)
    assert expected in {item.chunk_id for item in result.passages}
