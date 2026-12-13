import json

import httpx
from fastapi.testclient import TestClient

from herbie.api import create_app
from herbie.api_models import ApiSettings
from herbie.api_service import ApiService
from herbie.llm import GenerationRequest, Message, Target, generate
from herbie.llm_config import configured_targets
from herbie.llm_providers import (
    CLOUDFLARE_GPT_OSS,
    OVH_FREE_OLALA,
    SAMBANOVA_GPT_OSS,
    InferbaseProvider,
    OvhFreeProvider,
    SambaNovaProvider,
)
from herbie.provider_registry import Evidence, credential_fingerprint


def test_unqualified_routes_remain_unavailable_even_if_allowlisted(tmp_path, monkeypatch):
    model = SAMBANOVA_GPT_OSS
    path = tmp_path / "qualifications.json"
    env = {
        "SAMBANOVA_API_KEY": "test-key",
        "OVH_CLOUD_API_KEY": "test-key",
        "INFERBASE_API_KEY": "test-key",
        "HERBIE_V2_QUALIFICATIONS": str(path),
        "HERBIE_LLM_FREE_TARGETS": f"sambanova:{model},inferbase:openai-gpt-oss-120b",
    }
    monkeypatch.setattr("herbie.api_service.environment", lambda: env)
    service = ApiService(ApiSettings(engine="v2", conversation_db=tmp_path / "chat.sqlite"))
    with TestClient(create_app(service=service)) as api:
        disabled = {
            item["id"]: item for item in api.get("/api/v1/capabilities").json()["providers"]
        }
        assert disabled["sambanova"]["configured"] and not disabled["sambanova"]["available"]
        assert not disabled["inferbase"]["available"] and not disabled["ovhcloud"]["available"]
        payload = {"provider": "sambanova", "message": "Hello"}
        assert (
            api.post("/api/v1/chat", json=payload).json()["error"]["code"]
            == "provider_configuration"
        )
        path.write_text(
            json.dumps(
                {
                    "sambanova": Evidence(
                        model=model,
                        credential_fingerprint=credential_fingerprint(env, "sambanova"),
                        authenticated=True,
                        model_available=True,
                        free_confirmed=True,
                        decide=True,
                        compose=True,
                        conversation=True,
                    ).model_dump()
                }
            )
        )
        available = {
            item["id"]: item for item in api.get("/api/v1/capabilities").json()["providers"]
        }
        assert available["sambanova"]["available"] and available["sambanova"]["free_confirmed"]
        assert available["sambanova"]["qualification"] == "qualified"
        env["SAMBANOVA_API_KEY"] = "rotated-key"
        with httpx.Client() as client:
            assert service.model_target(client, env, "sambanova").adapter is None
        env["HERBIE_LLM_FREE_TARGETS"] = ""
        with httpx.Client() as client:
            assert service.model_target(client, env, "sambanova").adapter is None
            assert service.model_target(client, env, "inferbase").adapter is None


def test_sambanova_wire_contract_preserves_usage_and_discards_reasoning():
    request = GenerationRequest(
        (Message("user", "Hello"),),
        mode="native",
        reasoning_effort="low",
        schema={
            "type": "object",
            "properties": {"reply": {"type": "string"}},
            "required": ["reply"],
        },
    )

    def respond(http):
        assert str(http.url) == "https://api.sambanova.ai/v1/chat/completions"
        body = json.loads(http.content)
        assert body["model"] == SAMBANOVA_GPT_OSS
        assert body["reasoning_effort"] == "low" and body["max_tokens"] == 256
        assert body["response_format"]["type"] == "json_schema"
        assert "strict" not in body["response_format"]["json_schema"]
        return httpx.Response(
            200,
            json={
                "model": SAMBANOVA_GPT_OSS,
                "usage": {"prompt_tokens": 10, "completion_tokens": 6, "total_tokens": 16},
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"reply":"Hello"}', "reasoning_content": "PRIVATE"},
                    }
                ],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = generate(
            request,
            (
                Target(
                    "sambanova",
                    SAMBANOVA_GPT_OSS,
                    SambaNovaProvider(client, "test-key"),
                ),
            ),
            retries=0,
        )
    assert result.content == {"reply": "Hello"} and result.usage.total_tokens == 16
    assert "PRIVATE" not in repr(result)


def test_sambanova_cannot_be_part_of_automatic_provider_order():
    env = {"HERBIE_LLM_PROVIDER_ORDER": "groq,sambanova", "SAMBANOVA_API_KEY": "test-key"}
    with httpx.Client() as client:
        targets = configured_targets(client, env, fallback=True)
    assert [target.provider for target in targets] == ["groq"]


def test_agent_quality_and_historical_rate_limit_do_not_block_verified_free_keys(
    tmp_path, monkeypatch
):
    env = {
        "GROQ_API_KEY": "groq-local-key",
        "SAMBANOVA_API_KEY": "samba-local-key",
        "HERBIE_V2_QUALIFICATIONS": str(tmp_path / "qualifications.json"),
    }
    records = {
        "groq": Evidence(
            model="openai/gpt-oss-120b",
            authenticated=True,
            model_available=True,
            credential_fingerprint=credential_fingerprint(env, "groq"),
            free_confirmed=True,
            decide=True,
            compose=True,
            conversation=False,
        ),
        "sambanova": Evidence(
            model=SAMBANOVA_GPT_OSS,
            authenticated=True,
            model_available=True,
            credential_fingerprint=credential_fingerprint(env, "sambanova"),
            free_confirmed=True,
            failure="rate_limit",
        ),
    }
    (tmp_path / "qualifications.json").write_text(
        json.dumps({key: item.model_dump() for key, item in records.items()})
    )
    monkeypatch.setattr("herbie.api_service.environment", lambda: env)
    service = ApiService(ApiSettings(engine="v2", conversation_db=tmp_path / "chat.sqlite"))
    options = {item.id: item.models[0] for item in service.capabilities().providers}
    assert options["groq"].available and options["groq"].compatibility == "verified"
    assert options["groq"].answer_quality == "review_required"
    assert (
        options["sambanova"].available and options["sambanova"].availability_state == "rate_limited"
    )
    service.model_budget.block("sambanova", 10)
    assert not next(o for o in service.capabilities().providers if o.id == "sambanova").available


def test_ovh_does_not_send_inference_if_price_changed():
    calls = []

    def respond(request):
        calls.append(request.method)
        assert "authorization" not in request.headers
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": OVH_FREE_OLALA,
                        "pricing": {"prompt": "0", "completion": "0.1"},
                    }
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = generate(
            GenerationRequest((Message("user", "Hello"),)),
            (
                Target(
                    "ovhcloud",
                    OVH_FREE_OLALA,
                    OvhFreeProvider(client),
                ),
            ),
            retries=0,
        )
    assert calls == ["GET"] and result.error.code == "billing"


def test_inferbase_preflight_refuses_credit_balance():
    def respond(request):
        assert request.method == "GET" and request.url.path.endswith("/credits")
        return httpx.Response(
            200,
            json={
                "balance_micros": 1,
                "available_micros": 1,
                "purchased_available_micros": 1,
                "included_micros": 0,
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = generate(
            GenerationRequest((Message("user", "Hello"),)),
            (
                Target(
                    "inferbase",
                    "openai-gpt-oss-120b",
                    InferbaseProvider(client, "fake"),
                ),
            ),
            retries=0,
        )
    assert result.error.code == "billing"


def test_cloudflare_stays_manual_with_exact_approved_model(tmp_path, monkeypatch):
    env = {
        "CLOUDFLARE_ACCOUNT_ID": "a" * 32,
        "CLOUDFLARE_API_TOKEN": "test-key",
        "HERBIE_LLM_FREE_TARGETS": f"cloudflare:{CLOUDFLARE_GPT_OSS}",
        "HERBIE_V2_QUALIFICATIONS": str(tmp_path / "none.json"),
    }
    monkeypatch.setattr("herbie.api_service.environment", lambda: env)
    service = ApiService(ApiSettings(engine="v2", conversation_db=tmp_path / "chat.sqlite"))
    cloudflare = next(
        option for option in service.capabilities().providers if option.id == "cloudflare"
    )
    assert cloudflare.available and cloudflare.qualification == "manual_preview"


def test_v3_exact_registry_and_capability_states(tmp_path, monkeypatch):
    from herbie.provider_registry import MODELS, ROUTES, save_evidence

    assert len(MODELS) == 17
    assert all(model in ROUTES[provider].models for provider, model in MODELS)
    env = {
        "GROQ_GPT_OSS_120B_API_KEY": "owned-free-groq",
        "NVIDIA_API_KEY": "owned-free-nim",
        "HERBIE_V2_QUALIFICATIONS": str(tmp_path / "qualifications.json"),
    }
    monkeypatch.setattr("herbie.api_service.environment", lambda: env)
    model = "nvidia/nemotron-3.5-lightning-30b-a3b"
    service = ApiService(ApiSettings(engine="v2", conversation_db=tmp_path / "chat.sqlite"))
    save_evidence(
        env,
        "nvidia",
        Evidence(
            model=model,
            free_confirmed=True,
            credential_fingerprint=credential_fingerprint(env, "nvidia"),
        ),
    )
    with TestClient(create_app(service=service)) as api:
        config = api.get("/api/v1/capabilities").json()
        nvidia = next(row for row in config["providers"] if row["id"] == "nvidia")
        lightning = next(row for row in nvidia["models"] if row["id"] == model)
        assert lightning["standalone_verified"] and not lightning["application_qualified"]
        assert lightning["available"] and lightning["decide_tokens"] == 4096
        denied = api.post(
            "/api/v1/chat", json={"message": "Who is Doom?", "provider": "nvidia", "model": model}
        )
        assert denied.status_code == 409
        assert denied.json()["error"]["code"] == "model_qualification_required"
