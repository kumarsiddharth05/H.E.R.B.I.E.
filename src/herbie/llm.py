"""Provider-independent generation, validation, retry and usage accounting."""

import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from time import perf_counter, sleep
from typing import Literal, Protocol

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable

from herbie.records import canonical_json

OutputMode = Literal["text", "native", "prompt"]
TRANSIENT = {"rate_limit", "timeout", "connection", "unavailable"}
FALLBACK = TRANSIENT | {
    "configuration",
    "invalid_response",
    "model_unavailable",
    "unsupported_feature",
}


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class GenerationRequest:
    messages: tuple[Message, ...]
    temperature: float = 0
    max_output_tokens: int = 256
    timeout: float = 20
    mode: OutputMode = "text"
    schema: dict | None = None
    reasoning_effort: Literal["low", "medium", "high", "minimal", "none"] | None = None
    allow_partial_text: bool = False
    stream: bool = False
    preview: Callable[[str], None] | None = field(default=None, repr=False, compare=False)
    check_active: Callable[[], object] | None = field(default=None, repr=False, compare=False)
    register_stream: Callable[[Callable[[], None] | None], None] | None = field(
        default=None, repr=False, compare=False
    )


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class ProviderResponse:
    content: str
    reported_model: str | None = None
    usage: Usage | None = None
    serving_provider: str | None = None
    diagnostics: dict = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class ErrorInfo:
    code: str
    message: str
    http_status: int | None = None


class LLMError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int | None = None,
        retry_after: float | None = None,
        usage: Usage | None = None,
        reported_model: str | None = None,
        sent: bool = True,
        serving_provider: str | None = None,
        diagnostics: dict | None = None,
    ):
        super().__init__(message)
        self.info = ErrorInfo(code, message, status)
        self.retry_after = retry_after
        self.usage = usage
        self.reported_model = reported_model
        self.sent = sent
        self.serving_provider = serving_provider
        self.diagnostics = diagnostics or {}


class LLMProvider(Protocol):
    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse: ...


@dataclass(frozen=True)
class Target:
    provider: str
    model: str | None
    adapter: LLMProvider | None = field(default=None, repr=False)
    configuration_issue: str | None = None


@dataclass(frozen=True)
class Attempt:
    provider: str
    requested_model: str | None
    reported_model: str | None
    requested: bool
    latency_ms: float
    usage: Usage | None
    error: ErrorInfo | None
    next_action: Literal["return", "retry", "fallback", "stop"]
    retry_wait_seconds: float | None = None
    serving_provider: str | None = None


@dataclass(frozen=True)
class GenerationResult:
    status: Literal["ok", "failed"]
    content: str | dict | None
    provider: str | None
    model: str | None
    usage: Usage | None
    usage_complete: bool
    latency_ms: float
    attempts: tuple[Attempt, ...]
    output_mode: OutputMode
    validation_status: Literal["not_requested", "not_run", "valid", "invalid"]
    error: ErrorInfo | None
    schema_version: int = 1
    serving_provider: str | None = None


def local_references(schema: object) -> None:
    if isinstance(schema, dict):
        for name, value in schema.items():
            if name in {"$ref", "$dynamicRef", "$recursiveRef"} and (
                not isinstance(value, str) or not value.startswith("#")
            ):
                raise ValueError("only in-document JSON Schema references are supported")
            local_references(value)
    elif isinstance(schema, list):
        for item in schema:
            local_references(item)


def validate_request(request: GenerationRequest) -> Draft202012Validator | None:
    role_sequence = [message.role for message in request.messages]
    conversation = [role for role in role_sequence if role != "system"]
    if (
        not conversation
        or conversation[-1] != "user"
        or role_sequence != ["system"] * role_sequence.count("system") + conversation
        or any(
            role != ("user" if index % 2 == 0 else "assistant")
            for index, role in enumerate(conversation)
        )
        or any(not isinstance(m.content, str) or not m.content.strip() for m in request.messages)
    ):
        raise ValueError(
            "use optional leading system messages followed by alternating "
            "user/assistant turns ending with user"
        )
    if (
        not math.isfinite(request.temperature)
        or not 0 <= request.temperature <= 2
        or type(request.max_output_tokens) is not int
        or request.max_output_tokens < 1
        or not math.isfinite(request.timeout)
        or not 0 < request.timeout <= 120
    ):
        raise ValueError("invalid temperature, positive output token limit, or timeout")
    if request.mode == "text" and request.schema is None:
        return None
    if request.mode not in ("native", "prompt") or not isinstance(request.schema, dict):
        raise ValueError(
            "structured generation requires an object JSON Schema and native or prompt mode"
        )
    if request.schema.get("type") != "object":
        raise ValueError("structured generation requires a JSON object at the schema root")
    try:
        local_references(request.schema)
        json.dumps(request.schema, allow_nan=False)
        Draft202012Validator.check_schema(request.schema)
    except (SchemaError, TypeError, RecursionError):
        raise ValueError("invalid Draft 2020-12 JSON Schema") from None
    return Draft202012Validator(request.schema, registry=Registry())


def messages_with_schema(request: GenerationRequest) -> tuple[Message, ...]:
    if request.mode != "prompt":
        return request.messages
    rule = "Return only a JSON object matching this JSON Schema: " + canonical_json(request.schema)
    return (Message("system", rule), *request.messages)


def validate_content(text: str, validator: Draft202012Validator) -> dict:
    def pairs(items):
        values = dict(items)
        if len(values) != len(items):
            raise ValueError("duplicate JSON object key")
        return values

    def invalid_constant(_):
        raise ValueError("nonstandard JSON constant")

    detail = "invalid_json"
    try:
        parsed = json.loads(text, object_pairs_hook=pairs, parse_constant=invalid_constant)
        detail = "non_object"
        if not isinstance(parsed, dict):
            raise ValueError("schema requires an object")
        detail = "schema"
        issue = next(validator.iter_errors(parsed), None)
        if issue is not None:
            keyword = issue.validator
            if keyword in {"type", "required", "additionalProperties", "enum", "anyOf", "items"}:
                detail = keyword
            raise ValueError("schema mismatch")
        detail = "invalid_number"
        # Reject numbers that overflowed the JSON decoder into infinity.
        json.dumps(parsed, allow_nan=False)
        return parsed
    except (ValueError, RecursionError, Unresolvable):
        raise LLMError(
            "invalid_output",
            "Generated content failed local JSON Schema validation",
            diagnostics={"validation_detail": detail},
        ) from None


def cumulative_usage(history: Sequence[Attempt]) -> tuple[Usage | None, bool]:
    attempted = [item.usage for item in history if item.requested]
    keys = ("input_tokens", "output_tokens", "total_tokens")
    counts = [
        [
            getattr(usage, key)
            for usage in attempted
            if usage is not None and getattr(usage, key) is not None
        ]
        for key in keys
    ]
    aggregate = (
        Usage(*(sum(values) if values else None for values in counts)) if any(counts) else None
    )
    complete = bool(attempted) and all(len(values) == len(attempted) for values in counts)
    return aggregate, complete


def generate(
    request: GenerationRequest,
    targets: Sequence[Target],
    *,
    retries: int = 1,
    max_wait: float = 30,
    diagnose: Callable[[dict], None] | None = None,
) -> GenerationResult:
    started = perf_counter()
    history: list[Attempt] = []

    def finish(content=None, error=None, validation="not_run"):
        last = history[-1] if history else None
        usage, complete = cumulative_usage(history)
        return GenerationResult(
            status="ok" if error is None else "failed",
            content=content,
            provider=last.provider if last else None,
            model=(last.reported_model or last.requested_model) if last else None,
            usage=usage,
            usage_complete=complete,
            latency_ms=round((perf_counter() - started) * 1000, 2),
            attempts=tuple(history),
            output_mode=request.mode,
            validation_status="not_requested" if request.mode == "text" else validation,
            error=error,
            serving_provider=last.serving_provider if last else None,
        )

    try:
        validator = validate_request(request)
        if type(retries) is not int or not 0 <= retries <= 3 or not 0 <= max_wait <= 60:
            raise ValueError("retry count must be 0–3 and maximum retry wait must be 0–60 seconds")
    except ValueError as exc:
        return finish(error=ErrorInfo("invalid_request", str(exc)))
    if not targets:
        return finish(error=ErrorInfo("configuration", "No provider is configured"))

    for position, target in enumerate(targets):
        for ordinal in range(retries + 1):
            attempt_start = perf_counter()
            response = None
            requested = target.adapter is not None and target.model is not None
            try:
                if target.adapter is None or target.model is None:
                    raise LLMError(
                        "configuration", target.configuration_issue or "Provider is unconfigured"
                    )
                response = target.adapter.generate(target.model, request)
                content = (
                    response.content
                    if validator is None
                    else validate_content(response.content, validator)
                )
            except LLMError as exc:
                if diagnose is not None:
                    diagnose({**(response.diagnostics if response else {}), **exc.diagnostics})
                code = exc.info.code
                delay = exc.retry_after if exc.retry_after is not None else 2**ordinal
                if code in TRANSIENT and ordinal < retries and delay <= max_wait:
                    action = "retry"
                elif code in FALLBACK and position < len(targets) - 1:
                    action = "fallback"
                else:
                    action = "stop"
                history.append(
                    Attempt(
                        target.provider,
                        target.model,
                        response.reported_model if response else exc.reported_model,
                        requested and exc.sent,
                        round((perf_counter() - attempt_start) * 1000, 2),
                        response.usage if response else exc.usage,
                        exc.info,
                        action,
                        delay if action == "retry" else exc.retry_after,
                        response.serving_provider if response else exc.serving_provider,
                    )
                )
                if action == "retry":
                    sleep(delay)
                    continue
                if action == "fallback":
                    break
                return finish(
                    error=exc.info, validation="invalid" if code == "invalid_output" else "not_run"
                )
            if diagnose is not None:
                diagnose(response.diagnostics)
            history.append(
                Attempt(
                    target.provider,
                    target.model,
                    response.reported_model,
                    requested,
                    round((perf_counter() - attempt_start) * 1000, 2),
                    response.usage,
                    None,
                    "return",
                    serving_provider=response.serving_provider,
                )
            )
            return finish(content=content, validation="valid")
    raise AssertionError("generation must return a result")
