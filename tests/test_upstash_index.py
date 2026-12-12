import json
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from test_index import source, write_corpus
from upstash_vector.types import Data, FetchResult, QueryMode, SparseVector

from herbie import index_cli, index_corpus, upstash_index
from herbie.index_corpus import open_corpus
from herbie.index_sync import synchronize
from herbie.upstash_index import UpstashIndex
from herbie.vector_store import CloudError


class MockUpstash:
    def __init__(self):
        self.records = {}
        self.embed_count = 0
        self.fetch_count = 0
        self.write_count = 0
        self.delete_count = 0
        self.stale_fetch = False

    def info(self):
        return SimpleNamespace(
            dense_index=SimpleNamespace(
                dimension=1536,
                similarity_function="COSINE",
                embedding_model="text-embedding-3-small",
            ),
            sparse_index=SimpleNamespace(embedding_model="BM25"),
            namespaces={},
        )

    def range(self, *, namespace, **kwargs):
        assert namespace.startswith("herbie-")
        return SimpleNamespace(vectors=list(self.records.values()), next_cursor="")

    def fetch(self, ids, **kwargs):
        self.fetch_count += 1
        if self.stale_fetch:
            self.stale_fetch = False
            return [None for _ in ids]
        return [self.records.get(key) for key in ids]

    def upsert(self, vectors, **kwargs):
        self.write_count += 1
        for entry in vectors:
            self.embed_count += isinstance(entry, Data)
            self.records[entry.id] = FetchResult(
                id=entry.id,
                metadata=entry.metadata,
                data=entry.data,
                vector=[0.1] * 1536,
                sparse_vector=SparseVector(indices=[1], values=[2.0]),
            )
        self.stale_fetch = True
        return "Success"

    def delete(self, ids, **kwargs):
        self.delete_count += 1
        for key in ids:
            del self.records[key]


def test_incremental_sync_and_visibility(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(upstash_index, "sleep", waits.append)
    db = tmp_path / "corpus.db"
    client = MockUpstash()
    cloud = UpstashIndex(client, retries=0)

    def sync():
        with open_corpus(db, write=True, provider="upstash") as (inputs, owner):
            return synchronize(cloud, inputs.points, owner, batch_size=16)

    doc = source()
    write_corpus(db, doc)
    assert sync().new == 1
    assert waits == [1]
    fetched = client.fetch_count
    assert sync().unchanged == 1
    assert client.fetch_count == fetched
    assert client.write_count == client.embed_count == 1
    write_corpus(db, replace(doc, attribution="New attribution"))
    assert sync().modified == 1
    assert client.embed_count == 1
    (point,) = client.records.values()
    assert point.metadata["provenance"]["attribution"] == "New attribution"
    assert point.metadata["source_url"] == doc.source_url
    write_corpus(db, prune=True)
    assert sync().removed == client.delete_count == 1
    assert not client.records


def test_primary_offline_validation_skips_minilm(tmp_path, monkeypatch, capsys):
    def should_not_load():
        pytest.fail("Upstash must not use the MiniLM tokenizer")

    monkeypatch.setattr(index_corpus, "model_tokenizer", should_not_load)
    db = tmp_path / "corpus.db"
    write_corpus(db, source(text="café"))
    assert index_cli.main(["--db", str(db), "--dry-run"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["provider"] == "upstash"
    assert report["dense_input_byte_max"] == 5
    assert report["dense_token_limit"] == 8191
    write_corpus(db, source(revision=12, text="x" * 8192))
    assert index_cli.main(["--db", str(db), "--dry-run"]) == 1
    assert "8191-byte Upstash guard" in capsys.readouterr().err


def test_filtered_hybrid_query_uses_hosted_data():
    def query(**kwargs):
        assert kwargs["query_mode"] == QueryMode.HYBRID
        assert kwargs["filter"] == "continuity = 'mcu'"
        assert kwargs["data"] == "Doctor Doom"
        assert kwargs["namespace"] == "herbie-example"
        return []

    cloud = UpstashIndex(SimpleNamespace(query=query), retries=0)
    cloud.namespace = "herbie-example"
    assert cloud.query("Doctor Doom", filter_expression="continuity = 'mcu'") == []


@pytest.mark.parametrize(("status", "attempts"), [(401, 1), (403, 1), (429, 3)])
def test_bounded_retries_and_sanitized_errors(status, attempts, monkeypatch):
    request = httpx.Request("POST", "https://test.upstash.io/info")
    response = httpx.Response(status, request=request, headers={"Retry-After": "2"})
    calls = []
    waits = []
    monkeypatch.setattr(upstash_index, "sleep", waits.append)

    def fail():
        calls.append(True)
        raise httpx.HTTPStatusError("private credential", request=request, response=response)

    with pytest.raises(CloudError, match=f"HTTP {status}") as error:
        UpstashIndex(MockUpstash(), retries=2).call("Check index", fail)
    assert "private credential" not in str(error.value)
    assert len(calls) == attempts
    assert waits == [2] * (attempts - 1)
