import json
from copy import deepcopy
from dataclasses import asdict, replace
from types import SimpleNamespace

import httpx
import pytest
from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from herbie import index_cli, qdrant_index
from herbie.index_corpus import (
    DENSE_DIMENSION,
    DENSE_MODEL,
    SPARSE_MODEL,
    open_corpus,
    point_id,
)
from herbie.index_sync import synchronize
from herbie.ingestion import ingest
from herbie.qdrant_index import DENSE, SPARSE, CloudError, CloudIndex, CloudSettings
from herbie.records import parse_document, sha256
from herbie.wikipedia import WikipediaClient

OWNER = "test-owner"
COLLECTION = "test-index"
URL = "https://example.us-east.cloud.qdrant.io:6333"
TEST_KEY = "mock-credential-do-not-print"


def status_error(status, retry_after=None):
    headers = {"Retry-After": retry_after} if retry_after else {}
    return UnexpectedResponse(status, TEST_KEY, TEST_KEY.encode(), httpx.Headers(headers))


def collection_info(width=DENSE_DIMENSION, owner=OWNER, sparse_modifier=models.Modifier.IDF):
    return SimpleNamespace(
        config=SimpleNamespace(
            params=SimpleNamespace(
                vectors={DENSE: models.VectorParams(size=width, distance=models.Distance.COSINE)},
                sparse_vectors={SPARSE: models.SparseVectorParams(modifier=sparse_modifier)},
            ),
            metadata=qdrant_index.collection_metadata(owner),
        ),
    )


class MockClient:
    def __init__(self):
        self.info = None
        self.points = {}
        self.created = []
        self.embedded = []
        self.upserts = []
        self.deleted = []
        self.fail_after_apply = False
        self.fail_after_delete = False

    def get_collection(self, name):
        assert name == COLLECTION
        if self.info is None:
            raise status_error(404)
        return self.info

    def create_collection(self, name, **kwargs):
        assert name == COLLECTION
        self.created.append(kwargs)
        self.info = SimpleNamespace(
            config=SimpleNamespace(
                params=SimpleNamespace(
                    vectors=kwargs["vectors_config"], sparse_vectors=kwargs["sparse_vectors_config"]
                ),
                metadata=kwargs["metadata"],
            ),
        )
        return True

    def scroll(self, name, **kwargs):
        assert name == COLLECTION
        assert not kwargs["with_vectors"]
        return [
            models.Record(id=point.id, payload=deepcopy(point.payload))
            for point in self.points.values()
        ], None

    def retrieve(self, name, ids, **kwargs):
        assert name == COLLECTION
        if kwargs["with_payload"]:
            assert not kwargs["with_vectors"]
            return [
                models.Record(id=key, payload=self.points[key].payload)
                for key in ids
                if key in self.points
            ]
        assert set(kwargs["with_vectors"]) == {DENSE, SPARSE}
        return [models.Record(id=key, vector=self.points[key].vector) for key in ids]

    def upsert(self, name, points, **kwargs):
        assert name == COLLECTION and kwargs["wait"]
        self.upserts.append([str(point.id) for point in points])
        for point in points:
            if isinstance(point.vector[DENSE], models.Document):
                assert point.vector[DENSE].model == DENSE_MODEL
                assert point.vector[SPARSE].model == SPARSE_MODEL
                assert (
                    point.vector[DENSE].text == point.vector[SPARSE].text == point.payload["text"]
                )
                self.embedded.append(point.payload["text"])
                point = point.model_copy(
                    update={
                        "vector": {
                            DENSE: [1.0] + [0.0] * (DENSE_DIMENSION - 1),
                            SPARSE: models.SparseVector(indices=[2], values=[1.0]),
                        }
                    }
                )
            self.points[str(point.id)] = point
        if self.fail_after_apply:
            self.fail_after_apply = False
            raise ResponseHandlingException(httpx.ReadTimeout("simulated timeout"))
        return models.UpdateResult(status=models.UpdateStatus.COMPLETED)

    def delete(self, name, points_selector, **kwargs):
        assert name == COLLECTION and kwargs["wait"]
        for key in points_selector.points:
            self.points.pop(str(key), None)
            self.deleted.append(str(key))
        if self.fail_after_delete:
            self.fail_after_delete = False
            raise ResponseHandlingException(httpx.ReadTimeout("simulated timeout"))
        return models.UpdateResult(status=models.UpdateStatus.COMPLETED)


def source(revision=11, text="An English Wikipedia test passage.", page_id=7):
    document = WikipediaClient._document(
        {
            "query": {
                "pages": [
                    {
                        "pageid": page_id,
                        "ns": 0,
                        "title": f"Subject {page_id}",
                        "lastrevid": revision,
                        "extract": text,
                    }
                ]
            }
        }
    )
    return parse_document(asdict(document))


def write_corpus(db, *documents, prune=False):
    ingest(db, {doc.document_id: doc for doc in documents}, {}, prune=prune)


def sync(db, client, *, batch_size=1):
    with open_corpus(db, write=True) as (inputs, owner):
        return synchronize(
            CloudIndex(client, COLLECTION, 0), inputs.points, owner, batch_size=batch_size
        )


def test_sync_replay_and_payload_provenance(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    doc = source()
    write_corpus(db, doc)
    client = MockClient()
    first = sync(db, client)
    assert (first.new, first.embedding_inputs) == (1, 1)
    assert client.created[0]["vectors_config"][DENSE].size == 384
    assert client.created[0]["sparse_vectors_config"][SPARSE].modifier == models.Modifier.IDF
    (point,) = client.points.values()
    payload = point.payload
    assert point.id == point_id(payload["chunk_id"])
    assert payload["document_id"] == doc.document_id
    assert payload["entity_id"] == f"wikipedia:{doc.document_id}"
    assert payload["source_url"] == doc.source_url
    assert payload["revision_id"] == doc.revision_id
    assert payload["continuity"] == "unresolved"
    assert payload["provenance"]["attribution_url"] == doc.attribution_url
    assert payload["provenance"]["license"] == doc.license
    assert payload["content_hash"] == sha256(payload["text"])
    assert payload["dense_input_tokens"] > 0
    replay = sync(db, client)
    assert (replay.unchanged, replay.embedding_inputs, replay.new, replay.removed) == (1, 0, 0, 0)
    assert len(client.points) == len(client.embedded) == len(client.upserts) == 1


def test_duplicate_text_and_revision_change_reuse_vectors(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    a, b = source(), source(page_id=8)
    write_corpus(db, a, b)
    client = MockClient()
    first = sync(db, client)
    assert (first.new, first.embedding_inputs, first.vector_reuses) == (2, 1, 1)
    old_points = set(client.points)

    write_corpus(db, replace(a, revision_id=12), prune=True)
    updated = sync(db, client)
    assert (updated.new, updated.removed, updated.embedding_inputs, updated.vector_reuses) == (
        1,
        2,
        0,
        1,
    )
    assert len(client.points) == len(client.embedded) == 1
    assert old_points.isdisjoint(client.points)


def test_payload_change_reuses_existing_vector_and_point_id(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    original = source()
    write_corpus(db, original)
    client = MockClient()
    sync(db, client)
    (key,) = client.points
    write_corpus(db, replace(original, attribution="Updated contributor credit"))
    result = sync(db, client)
    assert (result.modified, result.embedding_inputs, result.vector_reuses) == (1, 0, 1)
    assert list(client.points) == [key]
    assert client.points[key].payload["provenance"]["attribution"] == "Updated contributor credit"


def test_changed_text_and_pruned_sources_synchronize(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    a = source()
    b = source(text="An independent passage.", page_id=8)
    write_corpus(db, a, b)
    client = MockClient()
    sync(db, client)
    old = set(client.points)
    write_corpus(db, source(revision=12, text="A revised passage."), prune=True)
    result = sync(db, client)
    assert (result.new, result.removed, result.embedding_inputs, result.unchanged) == (1, 2, 1, 0)
    assert old == set(client.deleted)
    assert list(client.points.values())[0].payload["text"] == "A revised passage."


def test_interrupted_upsert_reconciles_before_embedding_and_before_removal(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    write_corpus(db, source())
    client = MockClient()
    sync(db, client)
    write_corpus(db, source(revision=12, text="Revised content."))
    client.fail_after_apply = True
    with pytest.raises(CloudError, match="timed out"):
        sync(db, client)
    assert len(client.points) == 2
    assert client.deleted == []
    recovery = sync(db, client)
    assert (recovery.unchanged, recovery.removed, recovery.embedding_inputs) == (1, 1, 0)
    assert len(client.embedded) == 2
    assert len(client.points) == 1


def test_interrupted_delete_carries_no_false_pending_state(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    write_corpus(db, source())
    client = MockClient()
    sync(db, client)
    write_corpus(db, prune=True)
    client.fail_after_delete = True
    with pytest.raises(CloudError, match="timed out"):
        sync(db, client)
    recovery = sync(db, client)
    assert (recovery.removed, recovery.embedding_inputs) == (0, 0)
    assert not client.points
    assert len(client.deleted) == 1


def test_upsert_retry_checks_committed_batch_before_resending(tmp_path, monkeypatch):
    db = tmp_path / "knowledge.sqlite"
    write_corpus(db, source())
    client = MockClient()
    client.fail_after_apply = True
    monkeypatch.setattr(qdrant_index, "sleep", lambda seconds: None)
    with open_corpus(db, write=True) as (inputs, owner):
        plan = synchronize(CloudIndex(client, COLLECTION, 1), inputs.points, owner, batch_size=1)
    assert plan.embedding_inputs == len(client.upserts) == len(client.embedded) == 1


def test_collection_ownership_survives_an_interrupted_create(tmp_path):
    class InterruptedCreate(MockClient):
        def create_collection(self, name, **kwargs):
            super().create_collection(name, **kwargs)
            raise ResponseHandlingException(httpx.ReadTimeout("simulated timeout"))

    db = tmp_path / "knowledge.sqlite"
    write_corpus(db, source())
    client = InterruptedCreate()
    with pytest.raises(CloudError, match="timed out"):
        sync(db, client)
    owner = client.created[0]["metadata"]["herbie"]["corpus_id"]
    with open_corpus(db) as (_, stored_owner):
        assert owner == stored_owner
    assert sync(db, client).new == 1
    assert len(client.created) == 1


@pytest.mark.parametrize(
    "info",
    [
        collection_info(width=768),
        collection_info(owner="other"),
        collection_info(sparse_modifier=None),
    ],
)
def test_incompatible_collection_never_mutated(info):
    client = MockClient()
    client.info = info
    with pytest.raises(CloudError, match="collection"):
        synchronize(CloudIndex(client, COLLECTION, 0), {}, OWNER, batch_size=1)
    assert client.created == client.deleted == client.upserts == []


def test_foreign_point_blocks_synchronization(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    write_corpus(db, source())
    client = MockClient()
    sync(db, client)
    (point,) = client.points.values()
    point.payload["corpus_id"] = "foreign"
    with pytest.raises(CloudError, match="unmanaged"):
        sync(db, client)
    assert len(client.points) == len(client.upserts) == 1
    assert not client.deleted


def test_cloud_retry_is_bounded_and_redacts_credentials(monkeypatch):
    calls = []
    waits = []
    monkeypatch.setattr(qdrant_index, "sleep", waits.append)

    def throttled():
        calls.append(True)
        raise status_error(429, "7")

    cloud = CloudIndex(MockClient(), COLLECTION, 2)
    with pytest.raises(CloudError, match="HTTP 429") as failure:
        cloud.call("Upsert points", throttled)
    assert TEST_KEY not in str(failure.value)
    assert len(calls) == 3 and waits == [7, 7]
    with pytest.raises(CloudError, match="longer retry wait"):
        cloud.call("Upsert points", lambda: (_ for _ in ()).throw(status_error(429, "120")))
    assert waits == [7, 7]


@pytest.mark.parametrize("status", [401, 403])
def test_authentication_failures_are_terminal(status):
    calls = []

    def denied():
        calls.append(True)
        raise status_error(status)

    with pytest.raises(CloudError, match="denied access") as error:
        CloudIndex(MockClient(), COLLECTION, 3).call("Read collection", denied)
    assert len(calls) == 1
    assert TEST_KEY not in str(error.value)


def test_sdk_sends_inference_documents_over_http(monkeypatch):
    sent = []

    def handler(request):
        assert request.url.host == "example.us-east.cloud.qdrant.io"
        sent.append(json.loads(request.content))
        assert request.headers["api-key"] == TEST_KEY
        return httpx.Response(200, json={"result": {"status": "completed"}, "status": "ok"})

    monkeypatch.setattr(
        qdrant_index,
        "QdrantClient",
        lambda **kwargs: QdrantClient(**kwargs, transport=httpx.MockTransport(handler)),
    )
    client = qdrant_index.new_client(CloudSettings(URL, TEST_KEY, COLLECTION), timeout=30)
    try:
        CloudIndex(client, COLLECTION, 0).put(
            [
                models.PointStruct(
                    id=point_id("hello"), vector=qdrant_index.inference_vectors("hello")
                )
            ]
        )
    finally:
        client.close()
    vectors = sent[0]["points"][0]["vector"]
    assert vectors[DENSE] == {"text": "hello", "model": DENSE_MODEL}
    assert vectors[SPARSE]["model"] == SPARSE_MODEL
    assert vectors[SPARSE]["text"] == "hello"


def test_remote_dry_run_does_not_create_collection(tmp_path):
    db = tmp_path / "knowledge.sqlite"
    write_corpus(db, source())
    client = MockClient()
    with open_corpus(db) as (inputs, owner):
        assert owner is None
        preview = synchronize(
            CloudIndex(client, COLLECTION, 0), inputs.points, owner, batch_size=1, dry_run=True
        )
    assert preview.new == preview.embedding_inputs == 1
    assert not client.created and not client.upserts


def test_offline_cli_and_model_limit_before_remote_access(tmp_path, capsys, monkeypatch):
    db = tmp_path / "knowledge.sqlite"
    write_corpus(db, source())
    args = ["--db", str(db), "--provider", "qdrant"]
    assert index_cli.main([*args, "--dry-run"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["chunks"] == 1 and not report["remote_checked"]
    assert 0 < report["dense_input_token_min"] <= report["dense_token_limit"] == 256

    long_passage = "uncharacteristically " * 190
    write_corpus(db, source(revision=12, text=long_passage))
    monkeypatch.setenv("HERBIE_QDRANT_URL", URL)
    monkeypatch.setenv("HERBIE_QDRANT_API_KEY", TEST_KEY)
    monkeypatch.setenv("HERBIE_QDRANT_COLLECTION", COLLECTION)

    def fail_if_connected(*args):
        pytest.fail("An oversized passage must be rejected before calling Qdrant.")

    monkeypatch.setattr(qdrant_index, "new_client", fail_if_connected)
    assert index_cli.main([*args, "--sync"]) == 1
    assert "exceed the 256-token MiniLM limit" in capsys.readouterr().err


def test_cloud_configuration_rejects_nonmanaged_url_and_redacts_repr():
    config = {
        "HERBIE_QDRANT_URL": URL,
        "HERBIE_QDRANT_API_KEY": TEST_KEY,
        "HERBIE_QDRANT_COLLECTION": COLLECTION,
    }
    assert TEST_KEY not in repr(CloudSettings.from_env(config))
    config["HERBIE_QDRANT_URL"] = "https://example.cloud.qdrant.io.evil.example:6333"
    with pytest.raises(CloudError, match="Managed Cloud"):
        CloudSettings.from_env(config)


def test_upstash_supplement_survives_document_snapshot_pruning(tmp_path):
    import sqlite3
    from contextlib import closing

    from herbie.index_corpus import (
        INDEX_SCHEMA_VERSION,
        corpus_id,
        preserve_upstash_passages,
    )

    path = tmp_path / "corpus.sqlite"
    ingest(path, {}, {})
    with closing(sqlite3.connect(path)) as db, db:
        owner = corpus_id(db, create=True)
        text = "Revision-pinned subsection"
        chunk_id = sha256(text)
        payload = {
            "chunk_id": chunk_id,
            "text": text,
            "content_hash": sha256(text),
            "corpus_id": owner,
            "index_schema_version": INDEX_SCHEMA_VERSION,
            "provenance": {"revision_id": 42},
        }
        points = {point_id(chunk_id): payload}
        preserve_upstash_passages(db, points)
        preserve_upstash_passages(db, points)

    ingest(path, {}, {}, prune=True)
    with open_corpus(path, provider="upstash") as (desired, current_owner):
        assert current_owner == owner
        assert desired.points == points
