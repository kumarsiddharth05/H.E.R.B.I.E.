import json

import httpx
import pytest

from herbie.llm import GenerationRequest, Message, generate
from herbie.llm_config import configured_targets
from herbie.llm_providers import CLOUDFLARE_GPT_OSS

ACCOUNT = "0123456789abcdef" * 2
SETTINGS = {
    "CLOUDFLARE_ACCOUNT_ID": ACCOUNT,
    "CLOUDFLARE_LLM_MODEL": CLOUDFLARE_GPT_OSS,
    "CLOUDFLARE_API_TOKEN": "fixture-placeholder",
    "HERBIE_LLM_FREE_TARGETS": f"cloudflare:{CLOUDFLARE_GPT_OSS}",
}
SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string", "enum": ["Mjolnir"]}},
    "required": ["answer"],
    "additionalProperties": False,
}
NATIVE = GenerationRequest(
    (Message("user", "Return Stormbreaker"),), mode="native", schema=SCHEMA, max_output_tokens=512
)


@pytest.mark.parametrize(
    ("content", "model", "reason", "error"),
    [
        ('{"answer":"Mjolnir"}', CLOUDFLARE_GPT_OSS, "stop", None),
        ('{"answer":"Stormbreaker"}', CLOUDFLARE_GPT_OSS, "stop", "invalid_output"),
        ('{"answer":"Mjolnir"}', CLOUDFLARE_GPT_OSS, "length", "output_limit"),
        ('{"answer":"Mjolnir"}', "some-other-model", "stop", "invalid_response"),
    ],
)
def test_direct_native_call_is_bounded_and_validated(content, model, reason, error):
    def handler(request):
        assert str(request.url) == (
            f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai/v1/chat/completions"
        )
        assert request.headers["authorization"] == "Bearer fixture-placeholder"
        body = json.loads(request.content)
        assert body["stream"] is False and body["max_tokens"] == 512 and body["temperature"] == 0
        assert body["model"] == CLOUDFLARE_GPT_OSS
        assert body["response_format"]["json_schema"] == {
            "name": "herbie_response",
            "strict": True,
            "schema": SCHEMA,
        }
        return httpx.Response(
            200,
            json={
                "model": model,
                "usage": {"prompt_tokens": 17, "completion_tokens": 8, "total_tokens": 25},
                "choices": [{"message": {"content": content}, "finish_reason": reason}],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        targets = configured_targets(client, SETTINGS, provider="cloudflare", fallback=False)
        result = generate(NATIVE, targets, retries=0)
    assert result.usage.total_tokens == 25
    if error:
        assert result.content is None and result.error.code == error
    else:
        assert result.content == {"answer": "Mjolnir"} and result.serving_provider == "cloudflare"


@pytest.mark.parametrize(
    ("status", "code", "normalized"),
    [(429, 3036, "rate_limit"), (429, 3040, "unavailable"), (403, 5035, "billing")],
)
def test_provider_errors_are_normalized_without_exposing_server_text(status, code, normalized):
    response = httpx.Response(status, json={"errors": [{"code": code, "message": "private"}]})
    with httpx.Client(transport=httpx.MockTransport(lambda _: response)) as client:
        targets = configured_targets(client, SETTINGS, provider="cloudflare", fallback=False)
        result = generate(NATIVE, targets, retries=0)
    assert result.error.code == normalized and result.error.http_status == status
    assert "private" not in result.error.message and len(result.attempts) == 1


def test_cloudflare_stays_out_of_fallback_and_requires_confirmed_free_access():
    with httpx.Client() as client:
        targets = configured_targets(
            client,
            {**SETTINGS, "HERBIE_LLM_PROVIDER_ORDER": "groq,cloudflare"},
            fallback=True,
        )
        assert [target.provider for target in targets] == ["groq"]
        (missing_account,) = configured_targets(
            client, {**SETTINGS, "CLOUDFLARE_ACCOUNT_ID": ""}, provider="cloudflare", fallback=False
        )
        (unqualified,) = configured_targets(
            client,
            {**SETTINGS, "HERBIE_LLM_FREE_TARGETS": ""},
            provider="cloudflare",
            fallback=False,
        )
        (wrong_model,) = configured_targets(
            client, SETTINGS, provider="cloudflare", model="@cf/openai/gpt-oss-20b", fallback=False
        )
    assert missing_account.adapter is None and "ACCOUNT_ID" in missing_account.configuration_issue
    assert unqualified.adapter is None and "confirmed free" in unqualified.configuration_issue
    assert wrong_model.adapter is None and "exact" in wrong_model.configuration_issue
