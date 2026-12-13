"""Documented REST adapters for remote cloud generation."""

import json
import math
import re
from dataclasses import asdict, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import monotonic

import httpx

from herbie.conversation_markdown import followup_parts
from herbie.llm import GenerationRequest, LLMError, ProviderResponse, Usage, messages_with_schema

NIM_LIGHTNING = "nvidia/nemotron-3.5-lightning-30b-a3b"
NIM_SUPER = "nvidia/nemotron-3.5-super-vl-120b-a12b"
OPENROUTER_ULTRA = "nvidia/nemotron-3-ultra-550b-a55b:free"
SAMBANOVA_GPT_OSS = "gpt-oss-120b"
OVH_FREE_OLALA = "Olala-v1.0-mini-7A1B"
CLOUDFLARE_GPT_OSS = "@cf/openai/gpt-oss-120b"


def excluded_model(model: str) -> bool:
    family = model.rsplit("/", 1)[-1].split(":", 1)[0].lower()
    return family.startswith("gpt-oss-") and not re.fullmatch(
        r"gpt-oss-120b(?:-\d{8}|-\d{4}-\d{2}-\d{2})?", family
    )


def dictionary(value) -> dict:
    return value if isinstance(value, dict) else {}


def string(value) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def public_model(value) -> str | None:
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"[@A-Za-z0-9._:/-]{1,150}", value)
        else None
    )


def final_text(value) -> str | None:
    if not isinstance(value, str):
        return None
    value = re.sub(
        r"<(think|analysis|reasoning)\b[^>]*>.*?(?:</\1\s*>|\Z)",
        "",
        value,
        flags=re.I | re.S,
    )
    return string(value.strip())


def token_count(value) -> int | None:
    return value if type(value) is int and value >= 0 else None


def as_usage(prompt, completion, total) -> Usage | None:
    values = [token_count(value) for value in (prompt, completion, total)]
    return Usage(*values) if any(value is not None for value in values) else None


def seconds(value: str | None) -> float | None:
    if not value or len(value) > 80:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return float(value)
    try:
        return max(0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def duration(value) -> float | None:
    if not isinstance(value, str) or len(value) > 80:
        return None
    match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?", value)
    if not match or not any(match.groups()):
        return None
    hours, minutes, secs = (float(item or "0") for item in match.groups())
    delay = 3600 * hours + 60 * minutes + secs
    return delay if math.isfinite(delay) else None


def post(client: httpx.Client, url: str, headers: dict, body: dict, timeout: float):
    started = monotonic()
    timing = {
        "request_body_bytes": len(
            json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        )
    }
    try:
        limits = httpx.Timeout(timeout, connect=min(timeout, 10))
        with client.stream("POST", url, headers=headers, json=body, timeout=limits) as response:
            timing["response_headers_ms"] = round((monotonic() - started) * 1000)
            timing["provider_http_status"] = response.status_code
            content = bytearray()
            for part in response.iter_bytes():
                timing.setdefault("first_body_bytes_ms", round((monotonic() - started) * 1000))
                content.extend(part)
                if len(content) > 2 * 1024 * 1024:
                    raise LLMError(
                        "invalid_response",
                        "Provider response exceeded the size limit",
                        diagnostics=timing,
                    )
            timing["response_complete_ms"] = round((monotonic() - started) * 1000)
        response.extensions["herbie_timing"] = timing
    except httpx.TimeoutException as exc:
        phase = {
            httpx.ConnectTimeout: "connect",
            httpx.ReadTimeout: "read_inactivity",
            httpx.WriteTimeout: "write_inactivity",
            httpx.PoolTimeout: "pool",
        }.get(type(exc), "transport")
        raise LLMError(
            "timeout",
            "The cloud provider request timed out",
            diagnostics={**timing, "timeout_phase": phase},
        ) from None
    except httpx.TransportError:
        raise LLMError(
            "connection", "The cloud provider connection failed", diagnostics=timing
        ) from None
    try:
        payload = json.loads(content)
    except (ValueError, RecursionError):
        payload = None
    if response.is_success and not isinstance(payload, dict):
        raise LLMError(
            "invalid_response",
            "The cloud provider returned an unreadable response",
            diagnostics=timing,
        )
    return response, dictionary(payload)


def quota_headers(response: httpx.Response) -> dict[str, str]:
    return {
        key: value
        for key, value in response.headers.items()
        if (key.startswith("x-ratelimit-") or key == "retry-after")
        and re.fullmatch(r"[0-9dhms.:-]{1,48}", value)
    }


def error_for_status(
    response: httpx.Response,
    *,
    usage: Usage | None,
    retry_after: float | None,
    key_invalid: bool = False,
    embedded_status: int | None = None,
    serving_provider: str | None = None,
) -> None:
    status = embedded_status if response.is_success and embedded_status else response.status_code
    if response.is_success and embedded_status is None:
        return
    if key_invalid or status in (401, 403):
        code, message = "authentication", "Cloud provider rejected the credentials or permissions"
    elif status == 402:
        code, message = "billing", "Cloud provider requires a funded or eligible account"
    elif status == 429:
        code, message = "rate_limit", "Cloud provider rate or quota limit reached"
    elif status == 408:
        code, message = "timeout", "Cloud provider reported a request timeout"
    elif 500 <= status < 600:
        code, message = "unavailable", "Cloud provider service is unavailable"
    elif status == 404:
        code, message = "model_unavailable", "The configured provider model is unavailable"
    else:
        code, message = "invalid_request", "Cloud provider rejected the request"
    raise LLMError(
        code,
        message,
        status=status,
        retry_after=retry_after,
        usage=usage,
        serving_provider=serving_provider,
        diagnostics={
            **response.extensions.get("herbie_timing", {}),
            "quota_headers": quota_headers(response),
            "provider_http_status": status,
        },
    )


def incomplete(
    reason,
    usage: Usage | None,
    reported: str | None,
    serving_provider: str | None = None,
    *,
    diagnostics: dict | None = None,
    status: int | None = None,
):
    if reason in ("length", "MAX_TOKENS"):
        code, message = "output_limit", "Generation stopped at the configured output token limit"
    elif reason in (
        "content_filter",
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "MODEL_ARMOR",
        "REFUSAL",
    ):
        code, message = "blocked", "Cloud provider blocked or refused generation"
    else:
        code, message = "invalid_response", "Cloud provider did not return a complete text response"
    raise LLMError(
        code,
        message,
        status=status,
        usage=usage,
        reported_model=reported,
        serving_provider=serving_provider,
        diagnostics=diagnostics,
    )


def chat_body(model: str, request: GenerationRequest, token_field: str) -> dict:
    if excluded_model(model) and model not in {"openai/gpt-oss-20b", "@cf/openai/gpt-oss-20b"}:
        raise LLMError("invalid_request", "Only the 120B GPT-OSS variant is in scope", sent=False)
    body = {
        "model": model,
        "messages": [asdict(message) for message in messages_with_schema(request)],
        "temperature": request.temperature,
        "stream": False,
        token_field: request.max_output_tokens,
    }
    if request.mode == "native":
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "herbie_response", "strict": True, "schema": request.schema},
        }
    return body


def chat_response(
    response: httpx.Response,
    payload: dict,
    *,
    wait: float | None,
    routed: bool = False,
    allow_partial_text: bool = False,
) -> ProviderResponse:
    raw = dictionary(payload.get("usage"))
    usage = as_usage(
        raw.get("prompt_tokens"), raw.get("completion_tokens"), raw.get("total_tokens")
    )
    reported = public_model(payload.get("model"))
    served = string(payload.get("provider")) if routed else None
    choices = payload.get("choices")
    first = dictionary(choices[0]) if isinstance(choices, list) and choices else {}
    failure = payload.get("error") or first.get("error") if routed else None
    embedded = dictionary(failure).get("code")
    if (
        routed
        and response.is_success
        and failure
        and (type(embedded) is not int or not 400 <= embedded < 600)
    ):
        raise LLMError(
            "invalid_response",
            "The routed provider returned an unrecognized error",
            usage=usage,
            reported_model=reported,
            serving_provider=served,
        )
    error_for_status(
        response,
        usage=usage,
        retry_after=wait,
        embedded_status=embedded if failure else None,
        serving_provider=served,
    )
    message = dictionary(first.get("message"))
    reason = first.get("finish_reason")
    content = final_text(message.get("content"))
    if message.get("refusal"):
        reason = "REFUSAL"
    diagnostics = {
        **response.extensions.get("herbie_timing", {}),
        "finish_reason": reason
        if reason in ("stop", "length", "tool_calls", "content_filter", "REFUSAL", "MAX_TOKENS")
        else ("missing" if reason is None else "other"),
        "completion_text": "present" if content else "empty",
        "cached_input_tokens": token_count(
            dictionary(raw.get("prompt_tokens_details")).get("cached_tokens")
        ),
        "reasoning_tokens": token_count(
            dictionary(raw.get("completion_tokens_details")).get("reasoning_tokens")
        ),
        "provider_http_status": response.status_code,
        "quota_headers": quota_headers(response),
    }
    partial = allow_partial_text and reason in ("length", "MAX_TOKENS") and bool(content)
    if (reason != "stop" and not partial) or not content:
        incomplete(
            reason, usage, reported, served, diagnostics=diagnostics, status=response.status_code
        )
    return ProviderResponse(content, reported, usage, served, diagnostics)


def preview_text(text: str) -> str:
    clean, _ = followup_parts(final_text(text) or "")
    clean = re.sub(r"(?m)^\s*\[\[(?:followup|clarify)\]\].*$", "", clean, flags=re.I)
    clean = re.sub(r"(?:\[|【|［)[^\]】］\n]*(?:\]|】|］)", "", clean)
    clean = re.sub(r"\(\s*e\d+(?:-s\d+)?(?:\s*,\s*e\d+(?:-s\d+)?)*\s*\)", "", clean, flags=re.I)
    return re.sub(r"(?:\[|【|［|<|\()[^\]】］>\)\n]*\Z", "", clean).strip()


def stream_completion(client, url, headers, body, request, *, gemini=False):
    """Read provider SSE incrementally and reuse the normal final-response validators."""
    parts = []
    finish = None
    usage = None
    model = None
    ended = False
    limits = httpx.Timeout(request.timeout, connect=min(request.timeout, 10))
    try:
        with client.stream("POST", url, headers=headers, json=body, timeout=limits) as response:
            if not response.is_success:
                response.read()
                try:
                    return response, dictionary(response.json())
                except ValueError:
                    return response, {}
            if "text/event-stream" not in response.headers.get("Content-Type", ""):
                raise LLMError("invalid_response", "Provider did not return an event stream")
            if request.register_stream:
                request.register_stream(response.close)
            for line in response.iter_lines():
                if request.check_active:
                    request.check_active()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    ended = True
                    break
                chunk = dictionary(json.loads(data))
                if chunk.get("error") or dictionary(chunk.get("promptFeedback")).get("blockReason"):
                    raise LLMError("invalid_response", "Provider reported an error in the stream")
                if gemini:
                    model = chunk.get("modelVersion") or model
                    usage = chunk.get("usageMetadata") or usage
                    first = (chunk.get("candidates") or [{}])[0]
                    finish = first.get("finishReason") or finish
                    delta = "".join(
                        item.get("text", "")
                        for item in dictionary(first.get("content")).get("parts", [])
                        if not item.get("thought")
                    )
                else:
                    model = chunk.get("model") or model
                    usage = (
                        chunk.get("usage") or dictionary(chunk.get("x_groq")).get("usage") or usage
                    )
                    first = (chunk.get("choices") or [{}])[0]
                    finish = first.get("finish_reason") or finish
                    message = dictionary(first.get("delta"))
                    if message.get("refusal"):
                        raise LLMError("invalid_response", "The provider declined the request")
                    delta = message.get("content") or ""
                if delta:
                    parts.append(delta)
                    if request.preview:
                        request.preview(preview_text("".join(parts)))
            if request.check_active:
                request.check_active()
            if not finish or (not gemini and not ended):
                raise LLMError("invalid_response", "The provider stream ended before completion")
    except httpx.TimeoutException:
        if request.check_active:
            request.check_active()
        raise LLMError("timeout", "The provider stream timed out") from None
    except (httpx.TransportError, httpx.StreamError):
        if request.check_active:
            request.check_active()
        raise LLMError("connection", "The provider stream was interrupted") from None
    except (ValueError, TypeError, AttributeError, IndexError):
        raise LLMError("invalid_response", "The provider returned a malformed stream") from None

    finally:
        if request.register_stream:
            request.register_stream(None)

    text = "".join(parts)
    if gemini:
        return response, {
            "modelVersion": model,
            "usageMetadata": usage,
            "candidates": [{"finishReason": finish, "content": {"parts": [{"text": text}]}}],
        }
    return response, {
        "model": model,
        "usage": usage,
        "choices": [{"finish_reason": finish, "message": {"content": text}}],
    }


class GroqProvider:
    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self._key = key

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        if model.lower().startswith("groq/compound"):
            raise LLMError(
                "invalid_request",
                "Select a text-only Groq model without built-in tools",
                sent=False,
            )
        body = chat_body(model, request, "max_completion_tokens")
        if request.reasoning_effort is not None:
            body["reasoning_effort"] = request.reasoning_effort
            if request.reasoning_effort != "none":
                body["reasoning_format"] = "hidden"
        if request.mode == "prompt":
            body["response_format"] = {"type": "json_object"}
        endpoint = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self._key}"}
        if (request.stream or request.preview is not None) and request.mode == "text":
            response, payload = stream_completion(
                self.client, endpoint, headers, {**body, "stream": True}, request
            )
        else:
            response, payload = post(self.client, endpoint, headers, body, request.timeout)
        wait = seconds(response.headers.get("Retry-After"))
        if wait is None and response.status_code == 429:
            resets = [
                duration(response.headers.get(f"x-ratelimit-reset-{kind}"))
                for kind in ("tokens", "requests")
                if response.headers.get(f"x-ratelimit-remaining-{kind}") == "0"
            ]
            wait = max((delay for delay in resets if delay is not None), default=None)
        return chat_response(
            response,
            payload,
            wait=wait,
            allow_partial_text=request.mode == "text" and request.allow_partial_text,
        )


class SambaNovaProvider:
    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self._key = key

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        if model != SAMBANOVA_GPT_OSS:
            raise LLMError("invalid_request", "Select the exact SambaNova model", sent=False)
        body = chat_body(model, request, "max_tokens")
        if request.reasoning_effort is not None:
            body["reasoning_effort"] = request.reasoning_effort
        if request.mode == "native":
            # SambaNova accepts JSON Schema. Local validation remains authoritative.
            body["response_format"]["json_schema"].pop("strict")
        elif request.mode == "prompt":
            body["response_format"] = {"type": "json_object"}
        response, payload = post(
            self.client,
            "https://api.sambanova.ai/v1/chat/completions",
            {"Authorization": f"Bearer {self._key}"},
            body,
            request.timeout,
        )
        wait = seconds(response.headers.get("Retry-After"))
        if wait is None and response.status_code == 429:
            resets = [
                duration(response.headers.get(f"x-ratelimit-reset-requests{suffix}"))
                for suffix in ("", "-day")
                if response.headers.get(f"x-ratelimit-remaining-requests{suffix}") == "0"
            ]
            wait = max((reset for reset in resets if reset is not None), default=None)
        result = chat_response(
            response,
            payload,
            wait=wait,
            allow_partial_text=request.mode == "text" and request.allow_partial_text,
        )
        if result.reported_model is not None and result.reported_model != model:
            raise LLMError(
                "invalid_response",
                "SambaNova reported a different model",
                usage=result.usage,
                diagnostics=result.diagnostics,
            )
        return result


class OpenRouterProvider:
    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self._key = key

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+:free", model, re.ASCII):
            raise LLMError("invalid_request", "Use an explicit OpenRouter :free model", sent=False)
        if model == OPENROUTER_ULTRA and request.mode == "native":
            raise LLMError(
                "unsupported_feature",
                "The selected Ultra free route supports prompt JSON only",
                sent=False,
            )
        body = chat_body(model, request, "max_tokens")
        body["provider"] = {
            "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": {"prompt": 0, "completion": 0, "request": 0},
        }
        response, payload = post(
            self.client,
            "https://openrouter.ai/api/v1/chat/completions",
            {"Authorization": f"Bearer {self._key}"},
            body,
            request.timeout,
        )
        usage = dictionary(payload.get("usage"))
        cost = usage.get("cost")
        if response.is_success and (
            usage.get("is_byok") is True
            or payload.get("is_byok") is True
            or (cost is not None and (type(cost) not in (int, float) or cost != 0))
        ):
            raise LLMError(
                "billing",
                "OpenRouter did not report a free shared-provider response",
                status=response.status_code,
            )
        result = chat_response(
            response,
            payload,
            wait=seconds(response.headers.get("Retry-After")),
            routed=True,
            allow_partial_text=request.mode == "text" and request.allow_partial_text,
        )
        return replace(
            result,
            diagnostics={
                **result.diagnostics,
                "reported_cost": cost,
                "is_byok": usage.get("is_byok") if type(usage.get("is_byok")) is bool else None,
            },
        )


class NvidiaNimProvider:
    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self._key = key

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        if request.mode == "native" and model != NIM_SUPER:
            raise LLMError(
                "unsupported_feature",
                "Hosted native schema support is verified in the catalog only "
                "for NVIDIA Super VL. Use explicit prompt mode or another target.",
                sent=False,
            )
        body = chat_body(model, request, "max_tokens")
        if model == OPENROUTER_ULTRA.removesuffix(":free") and request.reasoning_effort == "none":
            body["chat_template_kwargs"] = {"enable_thinking": False}
        response, payload = post(
            self.client,
            "https://integrate.api.nvidia.com/v1/chat/completions",
            {"Authorization": f"Bearer {self._key}"},
            body,
            request.timeout,
        )
        return chat_response(
            response,
            payload,
            wait=seconds(response.headers.get("Retry-After")),
            allow_partial_text=request.mode == "text" and request.allow_partial_text,
        )


class OvhFreeProvider:
    """The public route stays anonymous and checks the live zero-price catalog."""

    BASE = "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1"

    def __init__(self, client: httpx.Client):
        self.client = client

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        if model != OVH_FREE_OLALA or request.max_output_tokens > 1024:
            raise LLMError("invalid_request", "Select the capped OVHcloud free model", sent=False)
        try:
            catalog = self.client.get(f"{self.BASE}/models", timeout=request.timeout)
        except httpx.TimeoutException:
            raise LLMError("timeout", "OVHcloud free catalog timed out", sent=False) from None
        except httpx.TransportError:
            raise LLMError(
                "connection", "OVHcloud free catalog is unreachable", sent=False
            ) from None
        error_for_status(
            catalog, usage=None, retry_after=seconds(catalog.headers.get("Retry-After"))
        )
        try:
            items = dictionary(catalog.json()).get("data")
        except ValueError:
            items = None
        record = (
            next((dictionary(item) for item in items if dictionary(item).get("id") == model), {})
            if isinstance(items, list)
            else {}
        )
        prices = dictionary(record.get("pricing"))
        if not prices or any(
            prices.get(key) != "0"
            for key in (
                "prompt",
                "completion",
                "request",
                "image",
                "input_cache_reads",
                "input_cache_writes",
            )
        ):
            raise LLMError("billing", "OVHcloud catalog did not confirm zero prices", sent=False)
        body = chat_body(model, request, "max_tokens")
        body["chat_template_kwargs"] = {"reasoning_effort": "disabled"}
        response, payload = post(
            self.client, f"{self.BASE}/chat/completions", {}, body, request.timeout
        )
        result = chat_response(
            response,
            payload,
            wait=seconds(response.headers.get("Retry-After")),
            allow_partial_text=request.mode == "text" and request.allow_partial_text,
        )
        if result.reported_model != model:
            raise LLMError(
                "invalid_response", "OVHcloud did not confirm the exact model", usage=result.usage
            )
        return result


class InferbaseProvider:
    """The caller must establish a managed-only key policy with one attempt."""

    BASE = "https://api.inferbase.ai/api/v1/inference"

    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self._headers = {"Authorization": f"Bearer {key}"}

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        if model != "openai-gpt-oss-120b" or request.max_output_tokens > 1024:
            raise LLMError("invalid_request", "Select the capped Inferbase model", sent=False)
        try:
            credits = self.client.get(
                f"{self.BASE}/credits", headers=self._headers, timeout=request.timeout
            )
        except httpx.TimeoutException:
            raise LLMError(
                "timeout", "Inferbase balance verification timed out", sent=False
            ) from None
        except httpx.TransportError:
            raise LLMError(
                "connection", "Inferbase balance verification failed", sent=False
            ) from None
        error_for_status(
            credits, usage=None, retry_after=seconds(credits.headers.get("Retry-After"))
        )
        try:
            balance = dictionary(credits.json())
        except ValueError:
            balance = {}
        fields = (
            "balance_micros",
            "available_micros",
            "purchased_available_micros",
            "included_micros",
        )
        if any(type(balance.get(field)) is not int or balance[field] != 0 for field in fields):
            raise LLMError(
                "billing", "Confirm a zero-credit Inferbase account before proceeding", sent=False
            )
        body = chat_body(model, request, "max_tokens")
        body["routing"] = {"scope": "inferbase", "intent": "text", "session_affinity": False}
        body["extended_thinking"] = False
        response, payload = post(
            self.client, f"{self.BASE}/chat/completions", self._headers, body, request.timeout
        )
        if response.status_code == 402 and dictionary(payload.get("error")).get("code") in {
            "free_plan_limit",
            "free_plan_capacity",
            "plan_limit",
        }:
            raise LLMError(
                "rate_limit",
                "Inferbase free allowance is unavailable",
                status=402,
                retry_after=seconds(response.headers.get("Retry-After")),
            )
        result = chat_response(
            response,
            payload,
            wait=seconds(response.headers.get("Retry-After")),
            allow_partial_text=request.mode == "text" and request.allow_partial_text,
        )
        usage = dictionary(payload.get("usage"))
        routing = dictionary(payload.get("routing"))
        if type(usage.get("cost_micros")) is not int or usage["cost_micros"] != 0:
            raise LLMError(
                "billing", "Inferbase did not report a zero-cost response", usage=result.usage
            )
        if (
            routing.get("chain_length") not in (None, 1)
            or routing.get("served_position") not in (None, 1)
            or result.reported_model != model
        ):
            raise LLMError(
                "invalid_response", "Inferbase did not confirm the pinned route", usage=result.usage
            )
        return result


class CloudflareProvider:
    def __init__(self, client: httpx.Client, key: str, account_id: str):
        if not re.fullmatch(r"[0-9a-fA-F]{32}", account_id):
            raise ValueError("CLOUDFLARE_ACCOUNT_ID must be a 32-digit hexadecimal account ID")
        self.client = client
        self._key = key
        self._endpoint = (
            f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions"
        )

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        if model not in {CLOUDFLARE_GPT_OSS, "@cf/openai/gpt-oss-20b"}:
            raise LLMError("invalid_request", "Select a registered Workers AI model", sent=False)
        body = chat_body(model, request, "max_tokens")
        if request.reasoning_effort is not None:
            body["reasoning_effort"] = request.reasoning_effort
        response, payload = post(
            self.client,
            self._endpoint,
            {"Authorization": f"Bearer {self._key}"},
            body,
            request.timeout,
        )
        wait = seconds(response.headers.get("Retry-After"))
        errors = payload.get("errors")
        codes = [dictionary(payload.get("error")).get("code")]
        if isinstance(errors, list):
            codes.extend(dictionary(error).get("code") for error in errors)
        for code, status, normalized, message in (
            (3036, 429, "rate_limit", "Workers AI daily free neuron allowance is exhausted"),
            (3040, 429, "unavailable", "Workers AI capacity is temporarily unavailable"),
            (5035, 403, "billing", "Workers AI requires a paid plan for this route"),
            (5007, 400, "model_unavailable", "Workers AI does not offer the requested model"),
            (5028, 410, "model_unavailable", "Workers AI retired the requested model"),
        ):
            if code in codes or str(code) in codes:
                daily_reset = None
                if code == 3036:
                    now = datetime.now(UTC)
                    daily_reset = (
                        86400 - (now - now.replace(hour=0, minute=0, second=0)).total_seconds()
                    )
                raise LLMError(
                    normalized,
                    message,
                    status=response.status_code if not response.is_success else status,
                    retry_after=daily_reset if daily_reset is not None else wait,
                )
        result = chat_response(
            response,
            payload,
            wait=wait,
            allow_partial_text=request.mode == "text" and request.allow_partial_text,
        )
        aliases = (model, model.removeprefix("@cf/"), model.rsplit("/", 1)[-1])
        if result.reported_model not in aliases:
            raise LLMError(
                "invalid_response", "Workers AI did not confirm the exact model", usage=result.usage
            )
        return ProviderResponse(
            result.content, result.reported_model, result.usage, "cloudflare", result.diagnostics
        )


def gemini_schema(value):
    if isinstance(value, list):
        return [gemini_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    mapped = {}
    for key, item in value.items():
        if key in {"properties", "$defs"} and isinstance(item, dict):
            mapped[key] = {name: gemini_schema(schema) for name, schema in item.items()}
        elif key == "const":
            mapped["enum"] = [item]
        elif key != "title":
            mapped[key] = gemini_schema(item)
    return mapped


class GeminiProvider:
    def __init__(self, client: httpx.Client, key: str):
        self.client = client
        self._key = key

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        gemma = model == "gemma-4-31b-it"
        if not gemma and not re.fullmatch(r"gemini-[A-Za-z0-9._-]+", model):
            raise LLMError("invalid_request", "Use an explicit Gemini model ID", sent=False)
        messages = messages_with_schema(request)
        generation = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_output_tokens,
        }
        if gemma and request.mode == "native":
            raise LLMError("unsupported_feature", "Gemma uses prompt JSON here", sent=False)
        if not gemma and request.mode != "text":
            generation["responseMimeType"] = "application/json"
        if not gemma and request.reasoning_effort in {"low", "minimal", "medium", "high"}:
            generation["thinkingConfig"] = {"thinkingLevel": request.reasoning_effort}
        if request.mode == "native":
            generation["responseJsonSchema"] = gemini_schema(request.schema)
        body = {
            "contents": [
                {
                    "role": "model" if message.role == "assistant" else "user",
                    "parts": [{"text": message.content}],
                }
                for message in messages
                if message.role != "system"
            ],
            "generationConfig": generation,
        }
        system = [{"text": message.content} for message in messages if message.role == "system"]
        if system and gemma:
            if not body["contents"] or body["contents"][0]["role"] != "user":
                raise LLMError("invalid_request", "Gemma needs a first user message", sent=False)
            body["contents"][0]["parts"] = [*system, *body["contents"][0]["parts"]]
        elif system:
            body["systemInstruction"] = {"parts": system}
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}"
        headers = {"x-goog-api-key": self._key}
        if (request.stream or request.preview is not None) and request.mode == "text" and not gemma:
            response, payload = stream_completion(
                self.client,
                f"{endpoint}:streamGenerateContent?alt=sse",
                headers,
                body,
                request,
                gemini=True,
            )
        else:
            response, payload = post(
                self.client, f"{endpoint}:generateContent", headers, body, request.timeout
            )
        raw = dictionary(payload.get("usageMetadata"))
        completion = token_count(raw.get("candidatesTokenCount"))
        thoughts = token_count(raw.get("thoughtsTokenCount"))
        if thoughts is not None:
            completion = (completion or 0) + thoughts
        usage = as_usage(raw.get("promptTokenCount"), completion, raw.get("totalTokenCount"))
        details = dictionary(payload.get("error")).get("details")
        details = [dictionary(item) for item in details] if isinstance(details, list) else []
        wait = seconds(response.headers.get("Retry-After"))
        if wait is None and response.status_code == 429:
            wait = max(
                (
                    value
                    for item in details
                    if item.get("@type") == "type.googleapis.com/google.rpc.RetryInfo"
                    and (value := duration(item.get("retryDelay"))) is not None
                ),
                default=None,
            )
        invalid = any(
            item.get("reason") in ("API_KEY_INVALID", "API_KEY_SERVICE_BLOCKED") for item in details
        )
        error_for_status(response, usage=usage, retry_after=wait, key_invalid=invalid)
        reported = public_model(payload.get("modelVersion"))
        candidates = payload.get("candidates")
        first = dictionary(candidates[0]) if isinstance(candidates, list) and candidates else {}
        parts = dictionary(first.get("content")).get("parts")
        content = (
            "".join(
                text
                for item in parts
                if not (part := dictionary(item)).get("thought")
                and isinstance(text := part.get("text"), str)
            )
            if isinstance(parts, list)
            else ""
        )
        content = final_text(content) or ""
        if dictionary(payload.get("promptFeedback")).get("blockReason"):
            incomplete("SAFETY", usage, reported)
        reason = first.get("finishReason")
        partial = request.mode == "text" and request.allow_partial_text and reason == "MAX_TOKENS"
        diagnostics = {
            **response.extensions.get("herbie_timing", {}),
            "finish_reason": {
                "STOP": "stop",
                "MAX_TOKENS": "length",
                "SAFETY": "content_filter",
            }.get(reason, "other")
            if isinstance(reason, str)
            else "missing",
            "reasoning_tokens": thoughts,
            "cached_input_tokens": token_count(raw.get("cachedContentTokenCount")),
            "visible_output_tokens": token_count(raw.get("candidatesTokenCount")),
            "completion_text": "present" if content.strip() else "empty",
            "provider_http_status": response.status_code,
            "quota_headers": quota_headers(response),
        }
        if (reason != "STOP" and not partial) or not content.strip():
            incomplete(
                reason, usage, reported, diagnostics=diagnostics, status=response.status_code
            )
        return ProviderResponse(content, reported, usage, diagnostics=diagnostics)
