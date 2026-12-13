import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier, Event
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from herbie import api_service
from herbie.agent import run_agent
from herbie.api import create_app
from herbie.api_models import ApiSettings
from herbie.api_service import ApiService
from herbie.conversation import APPLICATION_ID
from herbie.index_corpus import point_id
from herbie.llm import LLMError, ProviderResponse, Target
from herbie.llm_providers import CLOUDFLARE_GPT_OSS, CloudflareProvider
from herbie.query_resolution import Identity
from herbie.records import sha256
from herbie.vector_store import CloudError, SearchHit

THOR = Identity("thor", "Thor", "character", "mixed")
NAMES = {("thor",): (THOR,)}
TEXT = "Thor carries Mjolnir."
URL = "https://en.wikipedia.org/wiki/Thor_(Marvel_Comics)"
PRIVATE = "internal trace and credential placeholder"


class Corpus:
    def search(self, query, **kwargs):
        return [
            SearchHit(
                point_id("hammer"),
                0.8,
                {
                    "chunk_id": "hammer",
                    "content_hash": sha256(TEXT),
                    "document_id": "doc",
                    "source_url": URL,
                    "revision_id": 42,
                    "entity_id": THOR.entity_id,
                    "continuity": "mixed",
                    "provenance": {
                        "document_id": "doc",
                        "source_url": URL,
                        "revision_id": 42,
                        "title": "Thor",
                        "license": "CC BY-SA 4.0",
                        "attribution": "Wikipedia contributors",
                        "private": PRIVATE,
                    },
                },
                TEXT,
            )
        ]


class NativeModel:
    def __init__(self):
        self.prompts = []

    def generate(self, model, request):
        assert request.mode == "native"
        data = json.loads(request.messages[-1].content)
        self.prompts.append(data)
        return ProviderResponse(
            json.dumps(
                {
                    "status": "supported",
                    "unanswered": [],
                    "claims": [
                        {"kind": "fact", "text": TEXT, "refs": [data["evidence"][0]["id"]]},
                    ],
                }
            ),
            model,
        )


@pytest.fixture
def backend(tmp_path, monkeypatch):
    settings = ApiSettings(conversation_db=tmp_path / "memory.sqlite")
    service = ApiService(settings)
    model = NativeModel()
    monkeypatch.setattr(api_service, "registry", lambda _: ("corpus", NAMES))
    monkeypatch.setattr(
        api_service, "qualified_targets", lambda *_: (Target("mock", "mock", model),)
    )

    def answer(query, owner, targets, limits, rag_settings, names, *, remaining):
        assert owner == "corpus" and remaining() > 0
        return run_agent(
            query, Corpus(), targets, limits=limits, settings=rag_settings, names=names
        )

    monkeypatch.setattr(api_service, "cloud_answer", answer)
    return settings, service, model


@pytest.fixture
def client(backend):
    _, service, _ = backend
    with TestClient(create_app(service=service)) as client:
        yield client


def new_conversation(client):
    result = client.post("/api/v1/conversations", json={})
    assert result.status_code == 201
    return result.json()["id"]


def test_health_and_openapi(client):
    assert client.get("/health").json() == {"status": "ok"}
    schema = client.get("/openapi.json").json()
    assert set(schema["paths"]) == {
        "/health",
        "/ready",
        "/api/v1/chat",
        "/api/v1/chat/progress/{key}",
        "/api/v1/capabilities",
        "/api/v1/conversations",
        "/api/v1/conversations/{id}",
    }
    assert schema["paths"]["/api/v1/chat"]["post"]["responses"]["429"]
    assert client.get("/docs").status_code == 200


def test_readiness_checks_configuration_without_generating(backend, client, monkeypatch):
    calls = []

    @contextmanager
    def connection(timeout, *, check_active):
        check_active()
        assert 0 < timeout <= 5
        yield object()

    class Index:
        def __init__(self, client, retries):
            assert retries == 0

        def ensure_collection(self, owner, *, create):
            calls.append((owner, create))

    monkeypatch.setattr(api_service, "connect", connection)
    monkeypatch.setattr(api_service, "UpstashIndex", Index)
    assert client.get("/ready").json() == {
        "status": "ready",
        "checks": {
            "conversation_store": "ready",
            "knowledge_store": "ready",
            "vector_index": "ready",
            "inference_config": "ready",
        },
    }
    assert calls == [("corpus", False)] and not backend[2].prompts

    @contextmanager
    def offline(*args, **kwargs):
        raise CloudError(PRIVATE)
        yield

    monkeypatch.setattr(api_service, "connect", offline)
    response = client.get("/ready")
    assert (
        response.status_code == 503 and response.json()["checks"]["vector_index"] == "unavailable"
    )
    assert PRIVATE not in response.text and client.get("/health").is_success


def test_stateless_chat_preserves_citations_and_public_scope(client):
    response = client.post(
        "/api/v1/chat", json={"message": "What does Thor carry?", "continuity": "mcu"}
    )
    assert response.status_code == 200
    body = response.json()
    assert (
        body["answer"] == TEXT and body["status"] == "supported" and body["conversation_id"] is None
    )
    assert body["continuity"]["explicit_filter"] == "mcu"
    (citation,) = body["citations"]
    assert citation["source_url"] == URL and citation["revision_id"] == 42
    assert (
        citation["license"] == "CC BY-SA 4.0"
        and citation["attribution"] == "Wikipedia contributors"
    )
    assert body["claims"][0]["refs"] == [citation["id"]]
    assert PRIVATE not in response.text
    assert not {"rag", "generation", "searches", "effective_query"}.intersection(body)
    assert client.get("/api/v1/conversations").json()["conversations"] == []


def test_persistent_conversations_page_lifecycle_and_isolation(backend, client):
    first, second = new_conversation(client), new_conversation(client)
    response1 = client.post(
        "/api/v1/chat", json={"message": "Who is Thor?", "conversation_id": first}
    )
    assert response1.status_code == 200
    response2 = client.post(
        "/api/v1/chat", json={"message": "What does he carry?", "conversation_id": first}
    )
    assert response2.status_code == 200
    assert "Earlier referent: Thor" in backend[2].prompts[-1]["question"]
    page = client.get("/api/v1/conversations", params={"limit": 1}).json()
    assert [row["id"] for row in page["conversations"]] == [second]
    assert page["pagination"] == {"total": 2, "limit": 1, "offset": 0, "next_offset": 1}
    assert (
        client.get("/api/v1/conversations?limit=1&offset=1").json()["conversations"][0]["id"]
        == first
    )
    latest = client.get(f"/api/v1/conversations/{first}?limit=2").json()
    assert [row["role"] for row in latest["messages"]] == ["user", "assistant"]
    assert latest["messages"][1]["id"] == response2.json()["assistant_message_id"]
    assert latest["conversation"]["title"] == "Who is Thor?"
    assert latest["messages"][0]["response"] is None
    metadata = latest["messages"][1]["response"]
    assert metadata == {key: response2.json()[key] for key in metadata}
    assert metadata["claims"][0]["refs"] == [metadata["citations"][0]["id"]]
    assert metadata["citations"][0]["attribution"] == "Wikipedia contributors"
    assert latest["pagination"]["next_offset"] == 2 and latest["pagination"]["total"] == 4
    assert "effective_query" not in latest["messages"][0]
    assert (
        client.get(f"/api/v1/conversations/{first}?limit=2&offset=2").json()["messages"][0]["text"]
        == "Who is Thor?"
    )
    assert client.get(f"/api/v1/conversations/{second}").json()["messages"] == []
    deletion = client.delete(f"/api/v1/conversations/{first}")
    assert deletion.status_code == 204 and not deletion.content
    assert client.get(f"/api/v1/conversations/{first}").status_code == 404
    assert client.get(f"/api/v1/conversations/{second}").status_code == 200


def test_manual_rename_survives_first_turn_and_requires_no_inference(backend, client):
    ident = new_conversation(client)
    endpoint = f"/api/v1/conversations/{ident}"
    assert client.patch(endpoint, json={"title": "   "}).status_code == 422
    assert client.patch(endpoint, json={"title": "a" * 81}).status_code == 422
    assert (
        client.patch("/api/v1/conversations/" + str(uuid4()), json={"title": "Thor"}).status_code
        == 404
    )
    renamed = client.patch(endpoint, json={"title": "  Asgard   and the MCU  "})
    assert renamed.json()["title"] == "Asgard and the MCU"
    assert renamed.json()["revision"] == 0 and not backend[2].prompts
    reply = client.post(
        "/api/v1/chat", json={"message": "What does Thor carry?", "conversation_id": ident}
    )
    assert reply.status_code == 200
    assert client.get(endpoint).json()["conversation"]["title"] == "Asgard and the MCU"
    assert (
        client.get("/api/v1/conversations").json()["conversations"][0]["title"]
        == "Asgard and the MCU"
    )


def test_explicit_workers_ai_turns_restore_fresh_grounded_provenance(client, monkeypatch):
    prompts = []

    def inference(request):
        data = json.loads(json.loads(request.content)["messages"][-1]["content"])
        prompts.append(data)
        content = json.dumps(
            {
                "status": "supported",
                "unanswered": [],
                "claims": [{"kind": "fact", "text": TEXT, "refs": [data["evidence"][0]["id"]]}],
            }
        )
        return httpx.Response(
            200,
            json={
                "model": CLOUDFLARE_GPT_OSS,
                "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(inference)) as cloud:
        target = Target(
            "cloudflare", CLOUDFLARE_GPT_OSS, CloudflareProvider(cloud, "fixture", "0" * 32)
        )
        monkeypatch.setattr(api_service, "qualified_targets", lambda *_: (target,))
        ident = new_conversation(client)
        for question in ("Who is Thor?", "What does he carry?"):
            response = client.post(
                "/api/v1/chat", json={"message": question, "conversation_id": ident}
            )
            assert response.status_code == 200
            assert response.json()["claims"][0]["refs"] == [response.json()["citations"][0]["id"]]
        messages = client.get(f"/api/v1/conversations/{ident}").json()["messages"]
    assert "Earlier referent: Thor" in prompts[1]["question"]
    first, latest = messages[1]["response"], messages[3]["response"]
    assert first["citations"][0]["id"] != latest["citations"][0]["id"]
    assert latest["citations"][0]["source_url"] == URL
    assert latest["citations"][0]["attribution"] == "Wikipedia contributors"


def test_v1_transcripts_upgrade_without_fabricating_metadata(client, backend):
    settings, _, _ = backend
    ident = str(uuid4())
    with sqlite3.connect(settings.conversation_db) as db:
        # Use the actual Module 9 schema to verify the on-disk migration.
        db.executescript(Path("tests/fixtures/conversations_v1.sql").read_text(encoding="utf-8"))
        assert db.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
        created = "2026-12-12T00:00:00+00:00"
        db.execute("INSERT INTO conversations VALUES (?, ?, 1)", (ident, created))
        db.executemany(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    str(uuid4()),
                    ident,
                    1,
                    "user",
                    "Who  is Thor?",
                    created,
                    "Who is Thor?",
                    None,
                    None,
                ),
                (str(uuid4()), ident, 2, "assistant", TEXT, created, None, None, "supported"),
            ],
        )
    assert client.get("/api/v1/conversations").json()["conversations"][0]["title"] == "Who is Thor?"
    restored = client.get(f"/api/v1/conversations/{ident}").json()["messages"]
    assert restored[1]["text"] == TEXT and restored[1]["response"] is None
    assert restored[1]["status"] == "supported"
    with sqlite3.connect(settings.conversation_db) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2


def test_clarification_and_insufficient_evidence_are_successful_outcomes(
    backend, client, monkeypatch
):
    conversation = new_conversation(client)
    response = client.post(
        "/api/v1/chat", json={"message": "Who is his father?", "conversation_id": conversation}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "clarification_needed" and response.json()["clarification"]
    assert not backend[2].prompts

    class Empty:
        def search(self, *args, **kwargs):
            return []

    monkeypatch.setattr(
        api_service,
        "cloud_answer",
        lambda query, owner, targets, limits, settings, names, **_: run_agent(
            query, Empty(), targets, limits=limits, settings=settings, names=names
        ),
    )
    response = client.post("/api/v1/chat", json={"message": "What is his password?"})
    assert response.status_code == 200 and response.json()["status"] == "insufficient"
    assert response.json()["abstained"] and not response.json()["citations"]
    assert not backend[2].prompts


@pytest.mark.parametrize(
    "payload",
    [
        {"message": " "},
        {"message": "x" * 8192},
        {"message": "é" * 4096},
        {"message": "Thor?", "continuity": "not-a-medium"},
        {"message": "Thor?", "provider": PRIVATE},
        {"message": "Thor?", "conversation_id": "invalid"},
    ],
)
def test_chat_validation_has_consistent_errors_and_hides_input(client, payload):
    response = client.post("/api/v1/chat", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["issues"] and PRIVATE not in response.text


def test_missing_and_invalid_conversations(client):
    assert client.get("/api/v1/conversations?limit=0").status_code == 422
    assert client.get("/api/v1/conversations/bad").status_code == 422
    missing = str(uuid4())
    assert (
        client.delete(f"/api/v1/conversations/{missing}").json()["error"]["code"]
        == "conversation_not_found"
    )
    assert (
        client.post(
            "/api/v1/chat", json={"message": "Who is Thor?", "conversation_id": missing}
        ).status_code
        == 404
    )


@pytest.mark.parametrize(
    "fault, expected", [("rate_limit", 429), ("unavailable", 503), ("timeout", 504)]
)
def test_provider_errors_are_sanitized_and_failed_turns_are_atomic(
    client, monkeypatch, fault, expected
):
    conversation = new_conversation(client)

    class Broken:
        def generate(self, model, request):
            raise LLMError(fault, PRIVATE)

    monkeypatch.setattr(
        api_service, "qualified_targets", lambda *_: (Target("mock", "mock", Broken()),)
    )
    result = client.post(
        "/api/v1/chat", json={"message": "Who is Thor?", "conversation_id": conversation}
    )
    assert result.status_code == expected and PRIVATE not in result.text
    assert client.get(f"/api/v1/conversations/{conversation}").json()["messages"] == []


def test_simultaneous_turns_only_commit_one_snapshot(client, monkeypatch):
    conversation = new_conversation(client)
    barrier = Barrier(2, timeout=5)
    original = api_service.cloud_answer

    def concurrent(*args, **kwargs):
        barrier.wait()
        return original(*args, **kwargs)

    monkeypatch.setattr(api_service, "cloud_answer", concurrent)
    payload = {"message": "What does Thor carry?", "conversation_id": conversation}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(client.post, "/api/v1/chat", json=payload) for _ in range(2)]
        assert sorted(future.result(timeout=8).status_code for future in futures) == [200, 409]
    detail = client.get(f"/api/v1/conversations/{conversation}").json()
    assert detail["conversation"]["revision"] == 1 and len(detail["messages"]) == 2


def test_unexpected_exception_stays_inside_the_api(client, monkeypatch, caplog):
    def unexpected(*_args, **_kwargs):
        raise RuntimeError(PRIVATE)

    monkeypatch.setattr(api_service, "cloud_answer", unexpected)
    response = client.post("/api/v1/chat", json={"message": "Who is Thor?"})
    assert response.status_code == 500 and response.json()["error"]["code"] == "internal_error"
    assert PRIVATE not in response.text and PRIVATE not in caplog.text


def test_timeout_keeps_worker_slot_and_prevents_late_persistence(backend, monkeypatch):
    settings, service, _ = backend
    settings = settings.model_copy(update={"request_timeout": 0.25, "max_in_flight": 1})
    entered, release, finished = Event(), Event(), Event()
    original = api_service.cloud_answer
    append = service.conversations.append_turn

    def blocking(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=5)
        return original(*args, **{**kwargs, "remaining": lambda: 1.0})

    def observed_append(*args, **kwargs):
        try:
            return append(*args, **kwargs)
        finally:
            finished.set()

    monkeypatch.setattr(api_service, "cloud_answer", blocking)
    monkeypatch.setattr(service.conversations, "append_turn", observed_append)
    with TestClient(create_app(settings, service=service)) as client:
        conversation = new_conversation(client)
        payload = {"message": "Who is Thor?", "conversation_id": conversation}
        try:
            result = client.post("/api/v1/chat", json=payload)
            assert entered.is_set() and result.status_code == 504
            assert (
                client.post("/api/v1/chat", json=payload).json()["error"]["code"] == "server_busy"
            )
            assert client.get("/health").status_code == 200
        finally:
            release.set()
        assert finished.wait(timeout=5)
        assert client.get(f"/api/v1/conversations/{conversation}").json()["messages"] == []


def test_cors_accepts_only_configured_origins(backend, monkeypatch):
    _, service, _ = backend
    monkeypatch.setenv("HERBIE_API_CORS_ORIGINS", "http://localhost:5173,https://ui.example.test")
    settings = ApiSettings.from_environment()
    with TestClient(create_app(settings, service=service)) as client:
        headers = {"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"}
        allowed = client.options("/api/v1/chat", headers=headers)
        assert allowed.headers["access-control-allow-origin"] == headers["Origin"]
        headers["Origin"] = "https://unknown.example.test"
        assert (
            "access-control-allow-origin"
            not in client.options("/api/v1/chat", headers=headers).headers
        )
