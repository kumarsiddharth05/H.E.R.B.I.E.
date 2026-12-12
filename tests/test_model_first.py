import json
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from evaluation.stage_venom import ArticleText
from herbie.api import create_app
from herbie.api_models import ApiSettings
from herbie.api_service import ApiService
from herbie.index_corpus import point_id
from herbie.llm import LLMError, ProviderResponse, Target, Usage
from herbie.model_first import COMPOSE_TOKENS, DECISION_TOKENS
from herbie.records import sha256
from herbie.vector_store import CloudError, SearchHit


def segment(text, basis="conversation", refs=(), scope=None):
    return {"text": text, "basis": basis, "refs": list(refs), "continuity": scope}


def draft(*segments, gaps=(), followups=()):
    return {"segments": list(segments), "gaps": list(gaps), "followups": list(followups)}


def decision(action, intent, *segments, searches=(), focus=None):
    return {
        **draft(*segments),
        "action": action,
        "intent": intent,
        "focus": focus,
        "searches": list(searches),
    }


class OfflineModel:
    def __init__(self):
        self.responses = []
        self.requests = []

    def generate(self, model, request):
        assert model == "openai/gpt-oss-120b"
        assert request.mode == "native"
        assert request.max_output_tokens in (DECISION_TOKENS, COMPOSE_TOKENS)
        context = json.loads(request.messages[-1].content)
        self.requests.append(context)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if callable(response):
            response = response(context)
        return ProviderResponse(json.dumps(response), usage=Usage(70, 30, 100))


class OfflineStore:
    def __init__(self, responses):
        self.responses = responses
        self.requests = []

    def search(self, text, **kwargs):
        self.requests.append((text, kwargs))
        return self.responses


def hit(*, scope="marvel_comics"):
    text = "Eddie Brock was the original host of the Venom symbiote."
    url = "https://en.wikipedia.org/?curid=11"
    document = "en.wikipedia.org:11"
    metadata = {
        "chunk_id": "chunk-venom",
        "source_url": url,
        "content_hash": sha256(text),
        "entity_id": "venom",
        "revision_id": 20,
        "document_id": document,
        "continuity": scope,
        "provenance": {
            "document_id": document,
            "source_url": url,
            "revision_id": 20,
            "title": "Venom",
            "section": "Hosts",
            "attribution": "Wikipedia contributors",
        },
    }
    return SearchHit(point_id("chunk-venom"), 0.2, metadata, text)


@pytest.fixture
def vertical(tmp_path, monkeypatch):
    model = OfflineModel()
    service = ApiService(ApiSettings(engine="v2", conversation_db=tmp_path / "chat.sqlite"))
    monkeypatch.setattr(
        service,
        "model_target",
        lambda _client, _env, provider: Target(provider, "openai/gpt-oss-120b", model),
    )
    monkeypatch.setattr("herbie.api_service.registry", lambda _path: ("owner", {}))
    store = OfflineStore([hit()])

    @contextmanager
    def connect(*args, **kwargs):
        yield object()

    def index(*args, **kwargs):
        store.ensure_collection = lambda *args, **kwargs: None
        return store

    monkeypatch.setattr("herbie.api_service.connect", connect)
    monkeypatch.setattr("herbie.api_service.UpstashIndex", index)
    return TestClient(create_app(service=service)), model, store


def test_v2_transcript_and_source_provenance(vertical):
    client, model, store = vertical
    conversation = client.post("/api/v1/conversations").json()["id"]
    model.responses.extend(
        [
            decision(
                "reply", "conversation", segment("Hey! What corner of Marvel should we explore?")
            ),
            decision(
                "lookup",
                "explore",
                searches=("Venom hosts", "VENOM HOSTS", "Venom origin"),
                focus="Venom",
            ),
            lambda context: draft(
                segment(
                    "Start with Eddie Brock, Venom’s original host.",
                    "sourced",
                    [context["excerpts"][0]["id"]],
                    "marvel_comics",
                ),
                segment(
                    "The uneasy partnership is a good lens for reading Venom.",
                    "general",
                    scope="marvel_comics",
                ),
                followups=["Want to start with the hosts?"],
            ),
            decision("lookup", "factual", searches=("Venom MCU appearances",), focus="Venom"),
            draft(
                segment("I couldn’t establish his MCU appearances from my sources."),
                gaps=["MCU appearances"],
            ),
            decision(
                "reply",
                "hypothetical",
                segment("Imagine the bond as a negotiation over who is in control.", "speculation"),
                focus="Venom",
            ),
            decision("reply", "clarify", segment("Which host or adaptation do you mean?")),
        ]
    )

    def ask(message, **extra):
        response = client.post(
            "/api/v1/chat",
            json={
                "conversation_id": conversation,
                "message": message,
                **extra,
            },
        )
        assert response.status_code == 200, response.json()
        return response.json()

    first = ask("hi")
    assert first["status"] == "conversation"
    assert first["v2"]["inference_calls"] == 1 and not store.requests
    second = ask("let's go into rabbit hole of venom", provider="cloudflare")
    assert second["v2"]["provider"] == "cloudflare"
    assert second["v2"]["coverage"] == "mixed" and len(store.requests) == 2
    assert second["v2"]["total_tokens"] == 200
    assert len(second["citations"]) == 1 and second["citations"][0]["chunk_id"] == "chunk-venom"
    assert second["citations"][0]["revision_id"] == 20
    assert second["v2"]["segments"][0]["refs"] == [second["citations"][0]["id"]]
    assert second["v2"]["segments"][1]["refs"] == []
    store.responses = []
    third = ask("And what about him there?", continuity="mcu")
    assert third["abstained"] and third["unanswered"] == ["MCU appearances"]
    assert model.requests[-2]["transcript"][-1]["topic_hint"] == "Venom"
    assert model.requests[-1]["excerpts"] == []
    assert "mcu" in str(store.requests[-1][1])
    fourth = ask("What if the host and symbiote disagreed?")
    assert fourth["status"] == "speculative" and not fourth["citations"]
    fifth = ask("How about the other one?")
    assert fifth["status"] == "clarification_needed"
    saved = client.get(f"/api/v1/conversations/{conversation}").json()["messages"]
    assert saved[3]["response"]["citations"] == second["citations"]
    assert saved[3]["response"]["v2"] == second["v2"]


def test_fabricated_refs_are_downgraded_and_history_is_isolated(vertical):
    client, model, _ = vertical
    model.responses.append(
        decision("reply", "factual", segment("An unverified account.", "sourced", ["fake-id"]))
    )
    result = client.post("/api/v1/chat", json={"message": "What does the source say?"}).json()
    assert result["citations"] == []
    assert result["v2"]["segments"][0]["basis"] == "general"
    assert not model.requests[0]["transcript"]


def test_scope_mismatch_fails_closed(vertical):
    client, model, _ = vertical
    model.responses.append(
        decision("reply", "factual", segment("Wrong adaptation.", "general", scope="marvel_comics"))
    )
    response = client.post("/api/v1/chat", json={"message": "Tell me more", "continuity": "mcu"})
    assert response.status_code == 502


def test_provider_cooldown_has_no_retry_or_fallback(vertical):
    client, model, _ = vertical
    model.responses.append(LLMError("rate_limit", "PRIVATE", retry_after=27))
    for _ in range(2):
        response = client.post("/api/v1/chat", json={"message": "Hello"})
        assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
        assert "PRIVATE" not in response.text
    assert len(model.requests) == 1
    capabilities = client.get("/api/v1/capabilities").json()
    assert capabilities["providers"][0]["cooldown_seconds"] > 0
    assert capabilities["providers"][1]["qualification"] == "manual_preview"


def test_unavailable_lookup_can_compose_labeled_general_knowledge(vertical, monkeypatch):
    client, model, _ = vertical

    def blocked(*args, **kwargs):
        raise CloudError("internal retrieval error")

    monkeypatch.setattr("herbie.api_service.connect", blocked)
    model.responses += [
        decision("lookup", "explore", searches=("Venom",)),
        draft(segment("I can give a general overview of the topic.", "general")),
    ]
    response = client.post("/api/v1/chat", json={"message": "Tell me more about Venom"}).json()
    assert response["v2"]["retrieval_unavailable"]
    assert response["v2"]["coverage"] == "unverified"
    assert response["citations"] == []


@pytest.mark.parametrize(
    ("message", "intent", "reply", "basis", "scope"),
    [
        (
            "Who won Wimbledon yesterday?",
            "other",
            "I specialize in Marvel. Is there a Marvel rivalry you’d like to explore?",
            "conversation",
            None,
        ),
        (
            "What can you do?",
            "conversation",
            "I can help you explore Marvel and tell you where my information comes from.",
            "conversation",
            None,
        ),
        (
            "What about Earth-999999?",
            "factual",
            "I don’t have evidence to identify that universe.",
            "conversation",
            None,
        ),
    ],
)
def test_other_conversational_transcripts(vertical, message, intent, reply, basis, scope):
    client, model, store = vertical
    model.responses.append(decision("reply", intent, segment(reply, basis, scope=scope)))
    response = client.post("/api/v1/chat", json={"message": message})
    assert response.status_code == 200
    assert response.json()["answer"] == reply
    assert not store.requests


def test_article_parser_preserves_nested_headings_without_references_or_tables():
    article = ArticleText()
    article.feed(
        "<p>Lead<sup>[1]</sup>.</p><h2>History</h2><p>Part one.</p>"
        "<h3>Hosts</h3><table><tr><td><p>Infobox</p></td></tr></table>"
        "<p><b>Eddie</b> Brock.</p><h2>References</h2><p>Source list.</p>"
    )
    assert article.sections == {
        (): ["Lead."],
        ("History",): ["Part one."],
        ("History", "Hosts"): ["Eddie Brock."],
    }
