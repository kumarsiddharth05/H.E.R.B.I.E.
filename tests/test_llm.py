import json
from dataclasses import asdict, replace

import httpx
import pytest

from herbie import llm, llm_cli
from herbie.llm import GenerationRequest, Message, Target, generate
from herbie.llm_config import configured_targets
from herbie.llm_providers import (
    NIM_LIGHTNING,
    NIM_SUPER,
    OPENROUTER_ULTRA,
    GeminiProvider,
    GroqProvider,
    NvidiaNimProvider,
    OpenRouterProvider,
)

KEY = "test-placeholder-not-a-credential"
MESSAGES = (Message("system", "Follow the user's format."), Message("user", "Output a label."))
SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "string"}},
    "required": ["label"],
    "additionalProperties": False,
}
TEXT = GenerationRequest(MESSAGES)


def groq_reply(content="ok", reason="stop"):
    return {
        "model": "groq-set-model",
        "choices": [{"message": {"content": content}, "finish_reason": reason}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
    }


def gemini_reply(content="ok"):
    return {
        "modelVersion": "gemini-reported-version",
        "candidates": [
            {
                "content": {
                    "parts": [{"text": "hidden thoughts", "thought": True}, {"text": content}]
                },
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 7,
            "candidatesTokenCount": 3,
            "thoughtsTokenCount": 2,
            "totalTokenCount": 12,
        },
    }


@pytest.mark.parametrize("adapter,provider", [(GroqProvider, "groq"), (GeminiProvider, "gemini")])
def test_native_json_and_multi_turn_protocol(adapter, provider):
    request = replace(
        TEXT,
        messages=(*MESSAGES, Message("assistant", "What label?"), Message("user", "amber")),
        mode="native",
        schema=SCHEMA,
        max_output_tokens=404,
        timeout=3,
        temperature=0.4,
    )

    def handler(raw):
        body = json.loads(raw.content)
        assert raw.extensions["timeout"]["read"] == 3
        if provider == "groq":
            assert raw.url.host == "api.groq.com"
            assert raw.headers["Authorization"] == f"Bearer {KEY}"
            assert body["response_format"]["json_schema"]["strict"]
            assert body["response_format"]["json_schema"]["schema"] == SCHEMA
            assert body["messages"][2]["role"] == "assistant"
            assert body["max_completion_tokens"] == 404 and body["temperature"] == 0.4
            return httpx.Response(200, json=groq_reply('{"label":"amber"}'))
        assert raw.url.host == "generativelanguage.googleapis.com"
        assert raw.headers["x-goog-api-key"] == KEY and not raw.url.query
        assert body["systemInstruction"]["parts"] == [{"text": MESSAGES[0].content}]
        assert [item["role"] for item in body["contents"]] == ["user", "model", "user"]
        assert body["generationConfig"] == {
            "temperature": 0.4,
            "maxOutputTokens": 404,
            "responseMimeType": "application/json",
            "responseJsonSchema": SCHEMA,
        }
        return httpx.Response(200, json=gemini_reply('{"label":"amber"}'))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(request, [Target(provider, "gemini-test", adapter(client, KEY))])
    assert result.schema_version == 1 and result.validation_status == "valid"
    assert result.content == {"label": "amber"}
    assert result.usage.output_tokens == (2 if provider == "groq" else 5)
    assert result.usage_complete
    assert result.attempts[0].requested_model == "gemini-test"
    assert result.model == result.attempts[0].reported_model


def test_prompt_mode_injects_schema_and_validates_locally():
    def handler(raw):
        body = json.loads(raw.content)
        assert body["response_format"] == {"type": "json_object"}
        assert "JSON Schema" in body["messages"][0]["content"]
        return httpx.Response(200, json=groq_reply('{"label":"mint"}'))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(
            replace(TEXT, mode="prompt", schema=SCHEMA),
            [Target("groq", "test-model", GroqProvider(client, KEY))],
        )
    assert result.status == "ok" and result.validation_status == "valid"
    assert result.output_mode == "prompt"


@pytest.mark.parametrize(
    "malformed",
    [
        "not JSON",
        '{"label": false}',
        '{"label":"x","label":"y"}',
        '{"label":"x","extra":1}',
    ],
)
def test_invalid_json_never_succeeds_or_uses_fallback(malformed):
    def handler(_):
        return httpx.Response(200, json=groq_reply(malformed))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        targets = [
            Target("groq", "test-model", GroqProvider(client, KEY)),
            Target("gemini", "gemini-test", GeminiProvider(client, KEY)),
        ]
        result = generate(replace(TEXT, mode="native", schema=SCHEMA), targets)
    assert result.status == "failed" and result.error.code == "invalid_output"
    assert result.validation_status == "invalid" and result.content is None
    assert len(result.attempts) == 1 and result.usage.total_tokens == 7


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "authentication"), (402, "billing"), (400, "invalid_request"), (403, "authentication")],
)
def test_terminal_http_errors_are_sanitized_and_not_retried(status, code):
    def handler(_):
        return httpx.Response(status, json={"error": {"message": KEY}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(
            TEXT,
            [
                Target("groq", "test-model", GroqProvider(client, KEY)),
                Target("gemini", "gemini-test", GeminiProvider(client, KEY)),
            ],
        )
    assert result.error.code == code and result.error.http_status == status
    assert len(result.attempts) == 1 and result.attempts[0].next_action == "stop"
    assert KEY not in json.dumps(asdict(result))


def test_rate_limit_precedence_timeout_and_fallback_usage(monkeypatch):
    waits = []
    calls = []
    monkeypatch.setattr(llm, "sleep", waits.append)

    def handler(raw):
        calls.append(raw.url.host)
        if len(calls) == 1:
            return httpx.Response(
                429,
                headers={
                    "Retry-After": "2",
                    "x-ratelimit-remaining-tokens": "0",
                    "x-ratelimit-reset-tokens": "40s",
                },
                json={"usage": {"prompt_tokens": 1, "total_tokens": 1}},
            )
        if len(calls) == 2:
            raise httpx.ReadTimeout(KEY)
        return httpx.Response(200, json=gemini_reply())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(
            TEXT,
            [
                Target("groq", "test-model", GroqProvider(client, KEY)),
                Target("gemini", "gemini-test", GeminiProvider(client, KEY)),
            ],
        )
    assert waits == [2]
    assert [item.next_action for item in result.attempts] == ["retry", "fallback", "return"]
    assert [item.error.code for item in result.attempts[:2]] == ["rate_limit", "timeout"]
    assert result.provider == "gemini"
    assert result.usage.total_tokens == 13 and result.usage.input_tokens == 8
    assert not result.usage_complete and KEY not in json.dumps(asdict(result))


@pytest.mark.parametrize("provider", ["groq", "gemini"])
def test_provider_reset_hints_longer_than_budget_are_not_retried(provider, monkeypatch):
    waits = []
    monkeypatch.setattr(llm, "sleep", waits.append)

    def handler(_):
        if provider == "groq":
            return httpx.Response(
                429,
                headers={"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "3m"},
                json={},
            )
        return httpx.Response(
            429,
            json={
                "error": {
                    "details": [
                        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "120s"}
                    ]
                }
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = GroqProvider if provider == "groq" else GeminiProvider
        result = generate(TEXT, [Target(provider, "gemini-test", adapter(client, KEY))], retries=3)
    assert result.error.code == "rate_limit" and len(result.attempts) == 1
    assert waits == []


@pytest.mark.parametrize(
    ("response", "code"),
    [
        ({"error": {"details": [{"reason": "API_KEY_INVALID"}]}}, "authentication"),
        ({"promptFeedback": {"blockReason": "SAFETY"}}, "blocked"),
    ],
)
def test_gemini_specific_auth_and_safety_errors(response, code):
    def handler(_):
        return httpx.Response(400 if code == "authentication" else 200, json=response)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(TEXT, [Target("gemini", "gemini-test", GeminiProvider(client, KEY))])
    assert result.error.code == code


def test_no_network_for_invalid_schema_or_unconfirmed_free_access():
    def unexpected(_):
        pytest.fail("No inference request should be made")

    env = {
        "GROQ_API_KEY": KEY,
        "HERBIE_GROQ_MODEL": "test-model",
        "HERBIE_LLM_PROVIDER": "groq",
        "HERBIE_LLM_PROVIDER_ORDER": "gemini",
    }
    with httpx.Client(transport=httpx.MockTransport(unexpected)) as client:
        targets = configured_targets(client, env)
        result = generate(TEXT, targets)
        assert result.error.code == "configuration" and not result.attempts[0].requested
        assert len(targets) == 1
        env["HERBIE_LLM_FREE_TARGETS"] = "groq:test-model"
        result = generate(
            replace(TEXT, mode="native", schema={"type": "object", "$ref": "https://x.test"}),
            configured_targets(client, env),
        )
    assert result.error.code == "invalid_request" and not result.attempts


def test_configured_fallback_preserves_requested_models_and_records_missing_primary():
    env = {
        "HERBIE_LLM_PROVIDER_ORDER": "groq,gemini",
        "HERBIE_LLM_FALLBACK": "true",
        "HERBIE_GROQ_MODEL": "groq-model",
        "HERBIE_GEMINI_MODEL": "gemini-model",
        "GEMINI_API_KEY": KEY,
        "HERBIE_LLM_FREE_TARGETS": "gemini:gemini-model",
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=gemini_reply()))
    ) as client:
        result = generate(TEXT, configured_targets(client, env))
    assert result.status == "ok"
    assert [a.requested_model for a in result.attempts] == ["groq-model", "gemini-model"]
    assert not result.attempts[0].requested and result.attempts[0].next_action == "fallback"
    assert result.usage_complete


def test_cli_structured_configuration_error(monkeypatch, capsys):
    monkeypatch.setattr(llm_cli, "environment", lambda: {})
    assert llm_cli.main(["--json", "A sample prompt"]) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["error"]["code"] == "configuration"
    assert [a["provider"] for a in output["attempts"]] == ["groq", "openrouter", "gemini"]
    assert not any(a["requested"] for a in output["attempts"])


def test_default_models_keep_free_gate_and_explicit_override():
    env = {
        "GROQ_API_KEY": KEY,
        "OPENROUTER_API_KEY": KEY,
        "GEMINI_API_KEY": KEY,
        "HERBIE_LLM_FREE_TARGETS": "groq:openai/gpt-oss-120b,gemini:gemini-3.8-flash",
    }
    with httpx.Client() as client:
        targets = configured_targets(client, env)
        assert [(item.provider, item.model) for item in targets] == [
            ("groq", "openai/gpt-oss-120b"),
            ("openrouter", "nvidia/nemotron-3.5-super-vl:free"),
            ("gemini", "gemini-3.8-flash"),
        ]
        assert [item.adapter is not None for item in targets] == [True, False, True]
        (selected,) = configured_targets(client, env, provider="gemini")
        assert selected.model == "gemini-3.8-flash"
        assert len(configured_targets(client, {**env, "HERBIE_LLM_FALLBACK": "false"})) == 1


def test_unreadable_upstream_response_falls_back_and_marks_usage_unknown():
    def handler(raw):
        if raw.url.host == "api.groq.com":
            return httpx.Response(200, text="<html>unexpected</html>")
        return httpx.Response(200, json=gemini_reply())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(
            TEXT,
            [
                Target("groq", "model", GroqProvider(client, KEY)),
                Target("gemini", "gemini-model", GeminiProvider(client, KEY)),
            ],
        )
    assert result.status == "ok" and result.provider == "gemini"
    assert result.attempts[0].error.code == "invalid_response"
    assert result.attempts[0].usage is None and not result.usage_complete


def test_output_limit_preserves_usage_but_rejects_partial_text():
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json=groq_reply("incomplete", reason="length"))
        )
    ) as client:
        result = generate(TEXT, [Target("groq", "model", GroqProvider(client, KEY))])
    assert result.error.code == "output_limit"
    assert result.content is None and result.usage.total_tokens == 7


def test_openrouter_pins_free_route_and_records_serving_provider():
    model = "nvidia/nemotron-3.5-super-vl:free"

    def handler(raw):
        assert raw.url == "https://openrouter.ai/api/v1/chat/completions"
        assert raw.headers["Authorization"] == f"Bearer {KEY}"
        body = json.loads(raw.content)
        assert body["model"] == model and "models" not in body
        assert body["provider"] == {
            "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": {"prompt": 0, "completion": 0, "request": 0},
        }
        assert body["response_format"]["json_schema"]["schema"] == SCHEMA
        return httpx.Response(
            200,
            json={
                **groq_reply('{"label":"amber"}'),
                "model": model,
                "provider": "Nvidia",
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        env = {"OPENROUTER_API_KEY": KEY, "HERBIE_LLM_FREE_TARGETS": f"openrouter:{model}"}
        result = generate(
            replace(TEXT, mode="native", schema=SCHEMA),
            configured_targets(client, env, provider="openrouter", model=model),
        )
    assert result.status == "ok"
    assert result.serving_provider == result.attempts[0].serving_provider == "Nvidia"


def test_openrouter_embedded_rate_limit_honors_retry_after(monkeypatch):
    waits = []
    calls = []
    monkeypatch.setattr(llm, "sleep", waits.append)

    def handler(_):
        calls.append(True)
        if len(calls) == 1:
            return httpx.Response(
                200,
                headers={"Retry-After": "3"},
                json={"error": {"code": 429, "message": KEY}, "provider": "Nvidia"},
            )
        return httpx.Response(200, json=groq_reply())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(
            TEXT, [Target("openrouter", "nvidia/test:free", OpenRouterProvider(client, KEY))]
        )
    assert result.status == "ok" and waits == [3]
    assert result.attempts[0].error.code == "rate_limit"
    assert result.attempts[0].serving_provider == "Nvidia"
    assert KEY not in json.dumps(asdict(result))


@pytest.mark.parametrize("model", [NIM_LIGHTNING, NIM_SUPER])
def test_nim_structured_modes_are_explicit(model):
    mode = "prompt" if model == NIM_LIGHTNING else "native"

    def handler(raw):
        assert raw.url == "https://integrate.api.nvidia.com/v1/chat/completions"
        assert raw.headers["Authorization"] == f"Bearer {KEY}"
        body = json.loads(raw.content)
        assert body["model"] == model and not body["stream"]
        assert body["max_tokens"] == TEXT.max_output_tokens
        assert ("response_format" in body) == (mode == "native")
        return httpx.Response(200, json=groq_reply('{"label":"blue"}'))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(
            replace(TEXT, mode=mode, schema=SCHEMA),
            [Target("nvidia", model, NvidiaNimProvider(client, KEY))],
        )
    assert result.content == {"label": "blue"}


def test_unsupported_native_and_excluded_models_never_send_requests():
    def unexpected(_):
        pytest.fail("No generation request is permitted")

    with httpx.Client(transport=httpx.MockTransport(unexpected)) as client:
        result = generate(
            replace(TEXT, mode="native", schema=SCHEMA),
            [Target("nvidia", NIM_LIGHTNING, NvidiaNimProvider(client, KEY))],
        )
        assert result.error.code == "unsupported_feature" and not result.attempts[0].requested
        banned = f"openai/gpt-oss-{20}b:free"
        targets = configured_targets(
            client,
            {"OPENROUTER_API_KEY": KEY, "HERBIE_LLM_FREE_TARGETS": f"openrouter:{banned}"},
            provider="openrouter",
            model=banned,
        )
        assert targets[0].adapter is None
        result = generate(
            TEXT, [Target("openrouter", "vendor/paid", OpenRouterProvider(client, KEY))]
        )
        assert result.error.code == "invalid_request" and not result.attempts[0].requested


def test_openrouter_ultra_accepts_prompt_json_without_native_schema():
    def handler(raw):
        body = json.loads(raw.content)
        assert body["model"] == OPENROUTER_ULTRA
        assert "response_format" not in body
        assert "JSON Schema" in body["messages"][0]["content"]
        return httpx.Response(200, json=groq_reply('{"label":"blue"}'))

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        targets = [Target("openrouter", OPENROUTER_ULTRA, OpenRouterProvider(client, KEY))]
        structured = replace(TEXT, mode="prompt", schema=SCHEMA)
        assert generate(structured, targets).content == {"label": "blue"}
        rejected = generate(replace(structured, mode="native"), targets)
    assert rejected.error.code == "unsupported_feature"
    assert not rejected.attempts[0].requested


def test_gemma_prompt_mode_and_verified_thought_extraction():
    def handler(request):
        body = json.loads(request.content)
        assert request.url.path.endswith("/gemma-4-31b-it:generateContent")
        assert "systemInstruction" not in body
        assert "responseMimeType" not in body["generationConfig"]
        assert len(body["contents"][0]["parts"]) >= 2
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemma-4-31b-it",
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {"text": "reasoning", "thought": True},
                                {"text": '{"label":"amber"}'},
                            ]
                        },
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 5,
                    "candidatesTokenCount": 2,
                    "thoughtsTokenCount": 10,
                    "totalTokenCount": 17,
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        request = replace(TEXT, mode="prompt", schema=SCHEMA)
        result = generate(
            request, [Target("gemini", "gemma-4-31b-it", GeminiProvider(client, KEY))]
        )
    assert result.content == {"label": "amber"}
    assert result.usage.output_tokens == 12


def test_openrouter_blocks_byok_cost_without_fallback():
    def handler(_):
        return httpx.Response(200, json={**groq_reply(), "usage": {"cost": 0, "is_byok": True}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = generate(
            TEXT,
            [Target("openrouter", OPENROUTER_ULTRA, OpenRouterProvider(client, KEY))],
            retries=0,
        )
    assert result.error.code == "billing" and len(result.attempts) == 1
