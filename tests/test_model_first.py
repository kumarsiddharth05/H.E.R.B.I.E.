import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from evaluation.stage_venom import ArticleText
from herbie.api import create_app
from herbie.api_models import ApiSettings
from herbie.api_service import ApiService
from herbie.conversation import StoredMessage
from herbie.conversation_markdown import parse_answer, quote_options, split_followups
from herbie.index_corpus import point_id
from herbie.llm import LLMError, ProviderResponse, Target, Usage
from herbie.llm_providers import CLOUDFLARE_GPT_OSS, CloudflareProvider
from herbie.model_first import history_context
from herbie.records import sha256
from herbie.retrieval import passage
from herbie.vector_store import CloudError, SearchHit


def reply(text):
    return "[conversation] " + text


class Model:
    def __init__(self):
        self.responses = []
        self.calls = []

    def generate(self, _, request):
        context = json.loads(request.messages[-1].content)
        self.calls.append((request, context))
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        if callable(value):
            value = value(context)
        if isinstance(value, ProviderResponse):
            return value
        return ProviderResponse(
            json.dumps(value) if isinstance(value, dict) else value,
            usage=Usage(70, 30, 100),
        )


class Store:
    def __init__(self):
        self.responses = [hit()]
        self.calls = []

    def ensure_collection(self, *_args, **_kwargs):
        pass

    def search(self, text, **kwargs):
        self.calls.append((text, kwargs))
        return self.responses


def hit():
    text = "Eddie Brock became a host of the Venom symbiote."
    url = "https://en.wikipedia.org/?curid=11"
    document = "en.wikipedia.org:11"
    metadata = {
        "chunk_id": "chunk-venom",
        "source_url": url,
        "content_hash": sha256(text),
        "entity_id": "venom",
        "revision_id": 20,
        "document_id": document,
        "continuity": "marvel_comics",
        "provenance": {
            "document_id": document,
            "source_url": url,
            "revision_id": 20,
            "title": "Venom (character)",
            "section": "Hosts",
            "attribution": "Wikipedia contributors",
        },
    }
    return SearchHit(point_id("chunk-venom"), 0.2, metadata, text)


@pytest.fixture
def vertical(tmp_path, monkeypatch):
    model, store = Model(), Store()
    service = ApiService(ApiSettings(engine="v2", conversation_db=tmp_path / "chat.sqlite"))
    monkeypatch.setattr(
        service, "model_target", lambda _, _env, p: Target(p, CLOUDFLARE_GPT_OSS, model)
    )
    monkeypatch.setattr("herbie.api_service.registry", lambda _: ("owner", {}))

    @contextmanager
    def connect(*args, **kwargs):
        yield object()

    monkeypatch.setattr("herbie.api_service.connect", connect)
    monkeypatch.setattr("herbie.api_service.UpstashIndex", lambda *args, **kwargs: store)
    return TestClient(create_app(service=service)), model, store, service


def test_real_api_path_uses_plain_markdown_and_preserves_scoped_context(vertical):
    api, model, store, _ = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    model.responses.extend(
        [
            reply("Hey! What corner of Marvel should we explore?"),
            lambda context: (
                f"[sourced] Eddie Brock hosted the symbiote. [{context['excerpts'][0]['id']}]\n\n"
                "[general] Their rivalry makes a good starting point."
            ),
            "[general|marvel_comics] This is from another continuity.\n\n"
            "[conversation|mcu] I couldn’t establish his MCU appearances from my sources.",
            "[conversation] Which host do you mean?\n"
            "[[clarify]] Eddie Brock\n[[clarify]] Flash Thompson",
        ]
    )

    def ask(message, **data):
        result = api.post(
            "/api/v1/chat", json={"conversation_id": thread, "message": message, **data}
        )
        assert result.status_code == 200, result.text
        return result.json()

    assert ask("hi")["status"] == "conversation" and not store.calls
    lore = ask("Explore Venom", provider="cloudflare")
    assert lore["v2"]["coverage"] == "mixed"
    assert lore["citations"][0]["revision_id"] == 20
    assert lore["v2"]["inference_calls"] == 1 and len(store.calls) == 1
    assert [request.mode for request, _ in model.calls] == ["text", "text"]
    scope = ask("What about him there?", continuity="mcu")
    assert "another continuity" not in scope["answer"]
    assert model.calls[-1][1]["transcript"][-2]["text"] == "Explore Venom"
    assert "mcu" in str(store.calls[-1][1])
    assert ask("And the other one?")["status"] == "clarification_needed"
    saved = api.get(f"/api/v1/conversations/{thread}").json()["messages"]
    assert saved[3]["response"]["citations"] == lore["citations"]


def test_framework_is_prepared_before_single_generation_and_restored_from_transcript(vertical):
    import os
    from pathlib import Path

    api, model, _, _ = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    model.responses.append("A concise, independently generated comparison.")
    result = api.post(
        "/api/v1/chat",
        json={"conversation_id": thread, "message": "Compare Venom, Carnage and Toxin"},
    )
    assert result.status_code == 200, result.text
    payload = result.json()
    framework = payload["framework"]
    assert [
        subject["name"] for subject in framework["subjects"] if subject["role"] == "primary"
    ] == ["Venom (character)", "Carnage (character)", "Toxin (character)"]
    relations = framework["relationships"]
    assert [
        (row["source_name"], row["target_name"])
        for row in relations
        if row["predicate"] == "offspring"
    ] == [("Venom", "Carnage"), ("Carnage", "Toxin")]
    assert len(model.calls) == 1
    assert "registry_background" not in model.calls[0][1]
    assert "framework" not in model.calls[0][1]
    assert payload["answer"] == "A concise, independently generated comparison."

    saved_messages = api.get(f"/api/v1/conversations/{thread}").json()["messages"]
    saved = next(row for row in saved_messages if row["role"] == "assistant")
    assert saved["response"]["framework"] == framework

    model.responses.append("Deadpool was co-created by Rob Liefeld and Fabian Nicieza.")
    factual = api.post(
        "/api/v1/chat",
        json={"conversation_id": thread, "message": "Who created Deadpool?"},
    )
    assert factual.status_code == 200, factual.text
    factual_payload = factual.json()
    assert factual_payload["framework"]["facts"]
    assert len(model.calls) == 2
    if replay_path := os.environ.get("HERBIE_FRAMEWORK_REPLAY_PATH"):
        Path(replay_path).write_text(json.dumps([payload, factual_payload]), encoding="utf-8")


def test_framework_artifact_leakage_is_removed_without_losing_prose():
    events = []
    segments, _ = parse_answer(
        "The character has a complicated history.\n【registry_background】\n"
        "[[What are the differences between the Mark 50 and Mark 85 armors?]]",
        {},
        None,
        lambda phase, outcome, **details: events.append(details.get("reason")),
        plain_prose=True,
    )
    assert [segment.text for segment in segments] == ["The character has a complicated history."]
    assert "internal_framework_artifact_removed" in events


@pytest.mark.parametrize(
    "failed",
    [
        LLMError("invalid_response", "PRIVATE MODEL TEXT"),
        LLMError("output_limit", "PRIVATE PROVIDER TEXT"),
        " ",
    ],
)
def test_generation_fails_without_an_extra_inference_call(vertical, tmp_path, failed):
    api, model, store, _ = vertical
    model.responses += [failed]
    response = api.post("/api/v1/chat", json={"message": "Explore an origin"})
    assert response.status_code == 502
    assert len(model.calls) == 1 and len(store.calls) == 1
    log = (tmp_path / "chat.v2-diagnostics.jsonl").read_text()
    assert "PRIVATE" not in log and "Explore an origin" in log
    assert '"phase":"decide"' not in log


def test_partial_generation_is_persisted_and_visible_to_next_turn(vertical):
    api, model, _, _ = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    model.responses += [
        ProviderResponse(
            "[general] The symbiote has several hosts. The",
            usage=Usage(200, 90, 290),
            diagnostics={"finish_reason": "length"},
        ),
        reply("We can pick up from there."),
    ]

    def post(text):
        return api.post("/api/v1/chat", json={"message": text, "conversation_id": thread})

    result = post("What if the hosts joined forces?").json()
    assert result["v2"]["incomplete"] and result["v2"]["followups"]
    assert result["answer"] == "The symbiote has several hosts."
    assert model.calls[0][0].reasoning_effort == "low"
    assert post("Continue").status_code == 200
    assert model.calls[-1][1]["transcript"][-1]["incomplete"]


def test_a_lore_sized_direct_reply_is_labeled_unverified(vertical):
    api, model, store, _ = vertical
    model.responses.append("The character adopted a new identity.\n\nThis was a turning point.")
    result = api.post("/api/v1/chat", json={"message": "How did she become a hero?"}).json()
    assert result["v2"]["coverage"] == "unverified"
    assert all(item["basis"] == "general" for item in result["v2"]["segments"])
    assert len(model.calls) == 1 and len(store.calls) == 1


def test_rate_limit_keeps_cooldown_without_repeat_or_fallback(vertical):
    api, model, _, _ = vertical
    model.responses.append(LLMError("rate_limit", "PRIVATE", retry_after=27))
    for _ in range(2):
        response = api.post("/api/v1/chat", json={"message": "Hello"})
        assert response.status_code == 429 and int(response.headers["Retry-After"]) > 0
        assert "PRIVATE" not in response.text
    assert len(model.calls) == 1


def test_failed_retrieval_composes_and_conversations_are_isolated(vertical, monkeypatch):
    api, model, _, _ = vertical

    def blocked(*args, **kwargs):
        raise CloudError("private")

    monkeypatch.setattr("herbie.api_service.connect", blocked)
    model.responses += ["Here is an unverified overview.", reply("Welcome!")]
    result = api.post("/api/v1/chat", json={"message": "Tell me more about Venom"}).json()
    assert result["v2"]["retrieval_unavailable"] and result["v2"]["coverage"] == "unverified"
    assert api.post("/api/v1/chat", json={"message": "Hello"}).status_code == 200
    assert not model.calls[-1][1]["transcript"]


def test_markdown_validation_degrades_individual_blocks_and_sanitizes_citations():
    reasons = []

    def event(*_, reason):
        reasons.append(reason)

    segments, citations = parse_answer(
        "[sourced] Eddie hosted the symbiote. 【e-abcd-1】 ［e-fake-9］\n\n"
        "[sourced] [Another detail](https://example.com) [8]\n\n"
        "[general] " + ("long " * 800) + "\n\n[general] ",
        {"e-abcd-1": passage(hit(), 1, 1)},
        None,
        event,
    )
    assert [s.basis for s in segments] == ["sourced", "general", "general", "general"]
    assert citations[0].revision_id == 20 and segments[0].refs == ("e-abcd-1",)
    assert "https://" not in segments[1].text
    assert {
        "unknown_citation_removed",
        "model_link_removed",
        "oversized_block_split",
        "empty_block_removed",
        "citation_basis_downgraded",
    } <= set(reasons)


def test_cloudflare_accepts_partial_text_only_when_requested(tmp_path, monkeypatch):
    sent = []

    def respond(request):
        body = json.loads(request.content)
        sent.append(body)
        return httpx.Response(
            200,
            json={
                "model": CLOUDFLARE_GPT_OSS,
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {
                            "content": "[general] The symbiote has multiple hosts. Some",
                            "reasoning": "PRIVATE",
                        },
                    }
                ],
                "usage": {
                    "prompt_tokens": 50,
                    "completion_tokens": 20,
                    "total_tokens": 70,
                    "completion_tokens_details": {"reasoning_tokens": 12},
                },
            },
        )

    service = ApiService(ApiSettings(engine="v2", conversation_db=tmp_path / "chat.sqlite"))
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        target = Target(
            "cloudflare", CLOUDFLARE_GPT_OSS, CloudflareProvider(client, "test", "0" * 32)
        )
        monkeypatch.setattr(service, "model_target", lambda *_: target)
        with TestClient(create_app(service=service)) as api:
            response = api.post(
                "/api/v1/chat", json={"message": "Explore Venom", "provider": "cloudflare"}
            )
    assert response.status_code == 200 and response.json()["v2"]["incomplete"]
    assert [body["reasoning_effort"] for body in sent] == ["low"]
    assert "response_format" not in sent[-1]
    trace = (tmp_path / "chat.v2-diagnostics.jsonl").read_text()
    assert '"reasoning_tokens":12' in trace and "PRIVATE" not in trace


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


def test_scoped_lore_reply_uses_compose_and_keeps_context(vertical):
    api, model, store, _ = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    model.responses += [
        "[general] Eddie Brock and Flash Thompson are associated with Venom.",
        "[general|mcu] I can discuss the MCU separately.\n\n"
        "The retrieved material does not establish the same story for that continuity.\n\n"
        "[general|marvel_comics] Exclude this comics block.",
    ]
    for question in ("Explore Venom", "Was it different in the MCU?"):
        result = api.post("/api/v1/chat", json={"message": question, "conversation_id": thread})
        assert result.status_code == 200
    assert model.calls[-1][1]["required_segment_continuity"] == "mcu"
    assert "Venom" in store.calls[-1][0]
    assert "does not establish" in result.json()["answer"]
    assert "Exclude" not in result.json()["answer"]


def test_regenerate_replaces_the_latest_turn_and_searches_saved_title(vertical):
    api, model, _, _ = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    model.responses += [reply("First answer."), reply("Second answer.")]
    payload = {"message": "Hello again", "conversation_id": thread}
    first = api.post("/api/v1/chat", json=payload).json()
    assert api.get("/api/v1/conversations?q=HELLO").json()["pagination"]["total"] == 1
    result = api.post(
        "/api/v1/chat", json={**payload, "regenerate_message_id": first["assistant_message_id"]}
    )
    assert result.status_code == 200
    assert result.json()["assistant_message_id"] == first["assistant_message_id"]
    assert result.json()["user_message_id"] == first["user_message_id"]
    assert model.calls[-1][1]["transcript"] == []
    saved = api.get(f"/api/v1/conversations/{thread}").json()["messages"]
    assert [entry["text"] for entry in saved] == ["Hello again", "Second answer."]
    assert (
        api.post(
            "/api/v1/chat",
            json={
                **payload,
                "regenerate_message_id": first["user_message_id"],
            },
        ).status_code
        == 409
    )


def test_editorial_followups_are_optional_and_survive_persistence(vertical):
    api, model, _, _ = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    model.responses += [
        "[general] ## Divided loyalties\n\n[general] Two character arcs intersect here.\n\n"
        "[[followup]] What drives the rivalry?\n[[followup]] How does Brock change over time?\n"
        "[[followup]] Follow https://example.com?",
    ]
    result = api.post(
        "/api/v1/chat",
        json={
            "message": "What drives the rivalry?",
            "conversation_id": thread,
        },
    ).json()
    assert result["v2"]["followups"] == ["How does Brock change over time?"]
    assert "[[followup]]" not in result["answer"]
    saved = api.get(f"/api/v1/conversations/{thread}").json()["messages"][-1]
    assert saved["response"]["v2"]["followups"] == result["v2"]["followups"]


def test_exact_quote_cites_only_its_supporting_passage():
    source = passage(hit(), 1, 1)
    assert source is not None
    segments, citations = parse_answer(
        f"[quote|marvel_comics] {source.content}\n\n[e1]\n\n"
        "[quote|marvel_comics] A fabricated statement long enough to test. [e1]\n\n"
        "[general|marvel_comics] Some additional context.\n\n[e1]",
        {"e1": source},
        "marvel_comics",
        lambda *args, **kwargs: None,
    )
    assert [segment.refs for segment in segments] == [("e1",), ()]
    assert [citation.excerpt for citation in citations] == [source.content]
    assert "fabricated" not in " ".join(segment.text for segment in segments)


def test_explicit_quote_selects_a_request_local_sentence_through_compose(vertical):
    api, model, _, _ = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    model.responses += [
        lambda context: "[quote] [" + next(iter(context["quote_ids"])) + "]",
    ]
    response = api.post(
        "/api/v1/chat",
        json={
            "message": "Quote one sentence about Venom's host.",
            "conversation_id": thread,
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["v2"]["inference_calls"] == 1
    assert result["citations"][0]["excerpt"] == hit().text
    assert result["answer"] == "> " + hit().text
    saved = api.get(f"/api/v1/conversations/{thread}").json()["messages"][-1]
    assert saved["response"]["citations"] == result["citations"]


def test_compose_keeps_prose_and_resolves_quote_marker_after_single_newline():
    source = passage(hit(), 1, 1)
    assert source is not None
    evidence = {"e1": source}
    options = quote_options(evidence)
    ref = next(iter(options))
    segments, citations = parse_answer(
        f"[general] The sources distinguish different hosts.  \n[quote] [{ref}]\n[quote] [e9-s1]",
        evidence,
        None,
        lambda *args, **kwargs: None,
        quotes=options,
    )
    assert len(segments) == 2
    assert segments[0].refs == () and "[" not in segments[0].text
    assert segments[1].text == "> " + source.content
    assert [citation.id for citation in citations] == ["e1"]


def test_ordinary_turn_persists_qualification(tmp_path, vertical, monkeypatch):
    from herbie.provider_registry import Evidence, credential_fingerprint, save_evidence

    api, model, _, service = vertical
    route = "gemini-3.6-flash"
    env = {
        "GEMINI_API_KEY": "owned-free-gemini",
        "HERBIE_V2_QUALIFICATIONS": str(tmp_path / "trials.json"),
    }
    monkeypatch.setattr("herbie.api_service.environment", lambda: env)
    save_evidence(
        env,
        "gemini",
        Evidence(
            model=route,
            free_confirmed=True,
            credential_fingerprint=credential_fingerprint(env, "gemini"),
        ),
    )
    monkeypatch.setattr(
        service,
        "model_target",
        lambda client, env, provider, selected: Target(provider, selected, model),
    )
    thread = api.post("/api/v1/conversations").json()["id"]
    model.responses += ["[general] Eddie Brock hosted Venom."]
    payload = {
        "conversation_id": thread,
        "message": "Who hosted Venom?",
        "provider": "gemini",
        "model": route,
    }
    response = api.post("/api/v1/chat", json=payload)
    assert response.status_code == 200 and len(model.calls) == 1
    other = ApiService(service.settings)
    row = next(p for p in other.capabilities().providers if p.id == "gemini")
    qualified = next(m for m in row.models if m.id == route)
    assert qualified.application_qualified and qualified.available


def test_parenthesized_citations_require_known_passages_and_explicit_basis():
    source = passage(hit(), 1, 1)
    assert source is not None
    segments, citations = parse_answer(
        "[sourced] Eddie Brock hosted Venom (e1, e99).\n\n"
        "[general] Additional background (e1).\n\n"
        "[sourced] An unknown sentence (e1-s99).",
        {"e1": source},
        None,
        lambda *args, **kwargs: None,
    )
    assert [segment.refs for segment in segments] == [("e1",), (), ()]
    assert [citation.id for citation in citations] == ["e1"]
    assert all("e99" not in segment.text and "e1-s99" not in segment.text for segment in segments)


def test_v2_progress_and_cancellation_prevent_compose_and_persistence(vertical):
    api, model, _, _ = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    key = str(uuid4())
    progress = f"/api/v1/chat/progress/{key}"
    entered, released = Event(), Event()

    def blocked(_):
        entered.set()
        assert released.wait(5)
        return "[general] Venom has had multiple hosts."

    model.responses.append(blocked)
    with api, ThreadPoolExecutor() as executor:
        future = executor.submit(
            api.post,
            "/api/v1/chat",
            json={"conversation_id": thread, "message": "Explore Venom", "progress_id": key},
        )
        try:
            assert entered.wait(5)
            assert api.get(progress).json()["phase"] == "compose"
            duplicate = api.post(
                "/api/v1/chat", json={"conversation_id": thread, "message": "Explore Venom"}
            )
            assert duplicate.json()["error"]["code"] == "turn_in_progress"
            assert api.delete(progress).status_code == 204
            assert api.get(progress).json()["phase"] == "cancelling"
        finally:
            released.set()
        response = future.result(timeout=5)
    assert response.json()["error"]["code"] == "request_cancelled"
    assert len(model.calls) == 1
    assert not api.get(f"/api/v1/conversations/{thread}").json()["messages"]
    assert api.get(progress).status_code == 404


def test_extracted_followups_leave_no_orphan_heading():
    answer, questions = split_followups(
        "[sourced] Brock hosted Venom. [e1]\n\n## Follow-up questions\n"
        "[[followup]] What happened to Brock afterward?\n[[followup]] junk",
        (),
    )
    assert answer == "[sourced] Brock hosted Venom. [e1]"
    assert questions == ["What happened to Brock afterward?"]


def test_idle_and_model_switch_do_not_infer_and_submission_sends_only_selected_route(
    monkeypatch, tmp_path
):
    from herbie.llm_providers import GroqProvider

    requests = []

    def upstream(request):
        requests.append(request.url.host)
        assert json.loads(request.content)["model"] == "openai/gpt-oss-120b"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "stop", "message": {"content": "[conversation] Welcome!"}}
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(upstream)) as upstream_client:
        service = ApiService(ApiSettings(engine="v2", conversation_db=tmp_path / "test.sqlite"))
        original = service.model_target

        def target(client, env, provider, model=None):
            if provider == "groq":
                return Target(
                    provider, "openai/gpt-oss-120b", GroqProvider(upstream_client, "test")
                )
            return original(client, env, provider, model)

        monkeypatch.setattr(service, "model_target", target)
        monkeypatch.setattr("herbie.api_service.environment", dict)
        with TestClient(create_app(service=service)) as api:
            assert api.get("/health").status_code == 200
            assert api.get("/api/v1/capabilities").status_code == 200
            thread = api.post("/api/v1/conversations").json()["id"]
            assert api.get(f"/api/v1/conversations/{thread}").status_code == 200
            assert not requests
            result = api.post(
                "/api/v1/chat",
                json={"conversation_id": thread, "message": "Hi", "provider": "groq"},
            )
            assert result.status_code == 200
            assert requests == ["api.groq.com"]
            assert result.json()["v2"]["inference_calls"] == 1


def test_extended_history_keeps_relevant_earlier_user_context_within_budget():
    texts = ["Tell me about Knull's origin."] + ["Unrelated topic " * 70] * 35
    messages = [
        StoredMessage(str(i), "thread", i, "user", text, "", None, None, None)
        for i, text in enumerate(texts)
    ]
    context = history_context(messages, "How does Knull return?")
    assert context[0]["text"] == texts[0]
    assert len(context) == 5
    assert len(json.dumps(context, ensure_ascii=False, separators=(",", ":")).encode()) <= 3800


def test_grouped_references_only_resolve_supplied_ids():
    source = passage(hit(), 1, 1)
    segments, citations = parse_answer(
        "[sourced] Brock hosted Venom [e1, e2, e99].",
        {"e1": source, "e2": source},
        None,
        lambda *args, **kwargs: None,
    )
    assert segments[0].text == "Brock hosted Venom."
    assert [citation.id for citation in citations] == ["e1", "e2"]


def test_unrelated_results_are_omitted_from_comparison(vertical):
    api, model, _, _ = vertical
    model.responses.append("[general] Their motivations differ.")
    response = api.post("/api/v1/chat", json={"message": "Compare Doctor Doom and Magneto"})
    assert response.status_code == 200
    assert len(model.calls) == 1
    assert "excerpts" not in model.calls[0][1]


def test_visual_turn_persists_selected_subjects_and_avoids_repeating_images(vertical, monkeypatch):
    from herbie.assistant_response import EditorialImage

    api, model, _, service = vertical
    service.settings.editorial_images = True

    def photo(title, contact):
        slug = title.casefold().replace(" ", "-")
        return EditorialImage(
            entity=title,
            caption=title,
            url=f"https://upload.wikimedia.org/wikipedia/commons/{slug}.jpg",
            source_url=f"https://commons.wikimedia.org/wiki/File:{slug}.jpg",
            license="CC BY 4.0",
            license_url="https://creativecommons.org/licenses/by/4.0/",
            attribution="Fixture",
        )

    monkeypatch.setattr("herbie.editorial_images.article_image", photo)
    thread = api.post("/api/v1/conversations").json()["id"]
    payload = {"message": "Compare Chris Hemsworth and Tom Holland", "conversation_id": thread}
    model.responses.extend(
        ["[general] Chris Hemsworth and Tom Holland " + "in Marvel films. " * 10] * 2
    )
    first = api.post("/api/v1/chat", json=payload).json()
    assert len(first["v2"]["illustrations"]) == 2
    saved = api.get(f"/api/v1/conversations/{thread}").json()["messages"][-1]
    assert saved["response"]["v2"]["illustrations"] == first["v2"]["illustrations"]
    assert not api.post("/api/v1/chat", json=payload).json()["v2"]["illustrations"]
    assert len(model.calls) == 2


@pytest.mark.parametrize(
    ("question", "previous", "primary", "contextual"),
    [
        ("Who created Deadpool?", "Tell me about Venom", ["deadpool"], []),
        ("Tell me about Galactus", "", ["galactus"], []),
        ("Why does Doom hate Reed Richards?", "", ["doctor_doom", "mister_fantastic"], []),
        ("Why does he believe he can save humanity?", "Tell me about Doom", [], ["doctor_doom"]),
        (
            "How does his philosophy differ from Magneto's?",
            "Tell me about Doom",
            ["magneto"],
            ["doctor_doom"],
        ),
        ("How are Venom, Carnage and Toxin related?", "", ["venom", "carnage", "toxin"], []),
        ("How does Thor differ in comics and the MCU?", "", ["thor", "thor"], []),
        ("Compare Deadpool and Magneto", "", ["deadpool", "magneto"], []),
        ("Who created Ｄｅａｄｐｏｏｌ?", "", ["deadpool"], []),
        ("Hi", "", [], []),
    ],
)
def test_registry_and_context_for_retrieval(question, previous, primary, contextual):
    from herbie.model_first import compile_context
    from herbie.query_resolution import with_marvel_registry

    history = (
        [StoredMessage("id", "thread", 1, "user", previous, "", None, None, None)]
        if previous
        else []
    )
    events = {}
    store = Store()

    @contextmanager
    def reader():
        yield store

    data, evidence, *_ = compile_context(
        question,
        None,
        history,
        with_marvel_registry({}),
        reader,
        lambda: 10,
        lambda phase, outcome, **values: events.update({(phase, outcome): values}),
    )
    report = events["retrieval", "complete"]
    assert [value.rsplit(":", 1)[-1] for value in report["primary"]] == primary
    assert [value.rsplit(":", 1)[-1] for value in report["contextual"]] == contextual
    assert data["question"] == question
    assert not evidence  # The fixture only returns an Eddie Brock host passage.
    if question == "Hi":
        assert not store.calls


def test_creator_admission_needs_question_relevance_as_well_as_identity():
    from herbie.model_first import admission
    from herbie.query_resolution import resolve, with_marvel_registry

    registry = with_marvel_registry({})
    identities = resolve("Who created Deadpool?", registry)[0].candidates
    wrong_subject = passage(hit(), 1, 1)
    assert admission(wrong_subject, identities, {"created"}, None)[0] == "subject"
    from dataclasses import replace

    subject = replace(wrong_subject, entity_id=identities[0].entity_id)
    assert admission(subject, identities, {"created"}, None)[0] == "question"
    relevant = replace(subject, content="Rob Liefeld and Fabian Nicieza created Deadpool.")
    assert admission(relevant, identities, {"created"}, None)[0] == "eligible"


def test_subject_retry_targets_only_missing_entities_and_reserves_a_slot():
    from herbie.model_first import search_evidence
    from herbie.query_resolution import Identity

    def candidate(title, identifier, score):
        evidence = hit()
        metadata = dict(evidence.metadata, chunk_id=identifier, entity_id=title)
        metadata["provenance"] = dict(metadata["provenance"], title=title)
        text = f"{title} has a distinct history in passage {identifier}."
        metadata["content_hash"] = sha256(text)
        return SearchHit(point_id(identifier), score, metadata, text)

    class TargetedStore(Store):
        def search(self, text, **kwargs):
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                return [candidate("Doctor Doom", f"doom-{i}", 0.9) for i in range(6)]
            return [candidate("Venom", "unrelated", 1), candidate("Magneto", "magneto", 0.1)]

    store = TargetedStore()
    subjects = tuple(
        Identity(name, name, "character", "marvel_comics") for name in ("Doctor Doom", "Magneto")
    )
    evidence, failed, requests = search_evidence(
        store,
        {},
        ["Compare Doctor Doom and Magneto"],
        None,
        lambda: 30,
        subjects=subjects,
        question="Compare Doctor Doom and Magneto",
    )
    assert requests == 2 and not failed
    assert store.calls[1]["filter_expression"] == "provenance.title = 'Magneto'"
    assert [passage.entity_id for passage in evidence.values()][:2] == ["Doctor Doom", "Magneto"]
    assert len(evidence) <= 5
    assert all(p.entity_id != "Venom" for p in evidence.values())


@pytest.mark.parametrize(
    "question",
    [
        "Who created Deadpool?",
        "Let's explore the tragedy of Galactus.",
        "Why does Doctor Doom hate Reed Richards?",
        "But does he genuinely believe he is saving humanity?",
        "How does his philosophy differ from Magneto's?",
        "How are Venom, Carnage and Toxin related?",
        "What if Galactus no longer needed to consume planets?",
        "How does Scarlet Witch differ between comics and the MCU?",
    ],
)
def test_natural_prose_contract_keeps_original_question_in_one_call(vertical, question):
    api, model, _, _ = vertical
    model.responses.append("There are several ways to interpret that.")
    result = api.post("/api/v1/chat", json={"message": question})
    assert result.status_code == 200
    assert result.json()["answer"] == "There are several ways to interpret that."
    ((request, data),) = model.calls
    assert data["question"] == question
    assert "excerpts" not in data
    assert "[general]" not in request.messages[0].content
    assert request.mode == "text"


def test_plain_prose_admits_grouped_request_local_citations():
    source = passage(hit(), 1, 1)
    segments, citations = parse_answer(
        "Brock hosted Venom [e1, e2, e99]. [[unrecognized]]",
        {"e1": source, "e2": source},
        None,
        lambda *args, **kwargs: None,
        plain_prose=True,
    )
    assert segments[0].text.startswith("Brock hosted Venom.")
    assert [citation.id for citation in citations] == ["e1", "e2"]


@pytest.mark.parametrize("cancelled", [False, True])
def test_provider_stream_preview_and_persistence(vertical, monkeypatch, cancelled):
    from herbie.llm_providers import GroqProvider

    api, _, _, service = vertical
    thread = api.post("/api/v1/conversations").json()["id"]
    waiting = Event()
    closed = Event()
    release = Event()
    calls = []

    class LiveFixture(httpx.SyncByteStream):
        def __iter__(self):
            yield b'data: {"choices":[{"delta":{"content":"Partial reply"}}]}\n\n'
            waiting.set()
            assert release.wait(5)
            if not closed.is_set():
                yield (
                    b'data: {"choices":[{"delta":{"content":" is complete."},'
                    b'"finish_reason":"stop"}]}\n\n'
                )
                yield b"data: [DONE]\n\n"

        def close(self):
            closed.set()
            release.set()

    def upstream(request):
        calls.append(request)
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=LiveFixture()
        )

    with httpx.Client(transport=httpx.MockTransport(upstream)) as client:
        adapter = GroqProvider(client, "fixture")
        monkeypatch.setattr(
            service, "model_target", lambda *_: Target("groq", "openai/gpt-oss-120b", adapter)
        )
        key = str(uuid4())
        progress = f"/api/v1/chat/progress/{key}"
        with api, ThreadPoolExecutor() as executor:
            future = executor.submit(
                api.post,
                "/api/v1/chat",
                json={
                    "conversation_id": thread,
                    "message": "Hi",
                    "progress_id": key,
                },
            )
            try:
                assert waiting.wait(5)
                # Framework-enabled turns intentionally avoid exposing raw
                # provider fragments before composition and validation finish.
                assert api.get(progress).json()["preview"] == ""
                if cancelled:
                    assert api.delete(progress).status_code == 204
                else:
                    release.set()
                    result = future.result(timeout=5)
                    assert result.status_code == (409 if cancelled else 200), result.text
            finally:
                release.set()
    assert len(calls) == 1
    assert closed.is_set()
    messages = api.get(f"/api/v1/conversations/{thread}").json()["messages"]
    assert [entry["text"] for entry in messages] == (
        [] if cancelled else ["Hi", "Partial reply is complete."]
    )
