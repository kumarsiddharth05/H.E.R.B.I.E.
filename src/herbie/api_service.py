"""Adapt grounded agent results to the public API without exposing traces or credentials."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Event, Lock
from time import monotonic
from uuid import uuid4

import httpx

from herbie.agent import DEFAULT_LIMITS
from herbie.agent_runtime import cloud_answer, qualified_targets
from herbie.api_models import (
    ApiSettings,
    Capabilities,
    ChatRequest,
    ChatResponse,
    ProviderName,
    ProviderOption,
    ReadinessChecks,
    ReadinessResponse,
)
from herbie.assistant_response import AssistantResponse
from herbie.chat import ask_turn
from herbie.conversation import ConversationError, ConversationStore
from herbie.llm_config import DEFAULT_MODELS, configured_targets, environment
from herbie.llm_providers import CLOUDFLARE_GPT_OSS
from herbie.model_first import ProviderBudget, TurnFailure, converse
from herbie.query_resolution import registry
from herbie.rag import RagResult, RagSettings
from herbie.retrieval import prepare
from herbie.upstash_index import UpstashIndex, connect
from herbie.vector_store import CloudError


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: int | None = None):
        self.retry_after = retry_after
        self.status = status
        self.code = code
        self.message = message
        super().__init__(message)


class Deadline:
    def __init__(self, seconds: float):
        self.ends_at = monotonic() + seconds
        self.cancelled = Event()

    def remaining(self) -> float:
        seconds = self.ends_at - monotonic()
        if self.cancelled.is_set() or seconds <= 0:
            raise ApiError(504, "request_timeout", "The request exceeded its execution deadline.")
        return seconds


def _check_rag(rag: RagResult) -> None:
    if rag.status != "technical_failure":
        return
    code = rag.error.code if rag.error else "generation_failure"
    if code == "rate_limit":
        raise ApiError(
            429, "provider_rate_limit", "The inference provider reached its quota or rate limit."
        )
    if code == "timeout":
        raise ApiError(504, "provider_timeout", "The inference provider did not respond in time.")
    if code == "retrieval_failure":
        raise ApiError(
            503, "retrieval_unavailable", "The knowledge retrieval service is unavailable."
        )
    if code in {
        "authentication",
        "billing",
        "configuration",
        "connection",
        "unavailable",
        "model_unavailable",
    }:
        raise ApiError(
            503, "provider_unavailable", "The configured inference provider is unavailable."
        )
    raise ApiError(502, "generation_failed", "The provider did not return a valid grounded answer.")


def _public_answer(rag: RagResult) -> ChatResponse:
    return ChatResponse(answer=rag.answer, **AssistantResponse.from_rag(rag).model_dump())


class ApiService:
    def __init__(self, settings: ApiSettings):
        self.settings = settings
        self.conversations = ConversationStore(settings.conversation_db)
        self.model_budget = ProviderBudget()
        self.diagnostics_lock = Lock()

    def readiness(self, deadline: Deadline) -> ReadinessResponse:
        conversation = knowledge = inference = "unavailable"
        vector = "blocked"
        try:
            self.conversations.initialize()
            conversation = "ready"
        except (OSError, sqlite3.Error, ConversationError):
            pass
        deadline.remaining()
        owner = None
        try:
            owner, _ = registry(self.settings.knowledge_db)
            if owner:
                knowledge = "ready"
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            pass
        try:
            with httpx.Client(follow_redirects=False) as client:
                if any(
                    target.adapter is not None
                    for target in qualified_targets(client, environment())
                ):
                    inference = "ready"
        except ValueError:
            pass
        if owner:
            vector = "unavailable"
            try:
                with connect(
                    min(self.settings.upstream_timeout, deadline.remaining()),
                    check_active=deadline.remaining,
                ) as client:
                    UpstashIndex(client, retries=0).ensure_collection(owner, create=False)
                vector = "ready"
            except (CloudError, ValueError):
                pass
        checks = ReadinessChecks(
            conversation_store=conversation,
            knowledge_store=knowledge,
            vector_index=vector,
            inference_config=inference,
        )
        return ReadinessResponse(
            status="ready"
            if all(value == "ready" for value in checks.model_dump().values())
            else "not_ready",
            checks=checks,
        )

    @staticmethod
    def model_target(client: httpx.Client, env: dict[str, str], provider: ProviderName):
        model = DEFAULT_MODELS["groq"] if provider == "groq" else CLOUDFLARE_GPT_OSS
        return configured_targets(client, env, provider=provider, model=model, fallback=False)[0]

    def capabilities(self) -> Capabilities:
        result = Capabilities(engine=self.settings.engine)
        if self.settings.engine == "v2":
            env = environment()
            with httpx.Client(follow_redirects=False) as client:
                for provider in ("groq", "cloudflare"):
                    target = self.model_target(client, env, provider)
                    result.providers.append(
                        ProviderOption(
                            id=provider,
                            available=target.adapter is not None,
                            qualification="primary" if provider == "groq" else "manual_preview",
                            cooldown_seconds=self.model_budget.cooldown(provider),
                        )
                    )
        return result

    def _model_chat(self, request: ChatRequest, deadline: Deadline) -> ChatResponse:
        snapshot, messages = None, []
        if request.conversation_id is not None:
            snapshot, messages = self.conversations.read(str(request.conversation_id), limit=6)
        try:
            owner, names = registry(self.settings.knowledge_db)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            owner, names = None, {}

        @contextmanager
        def reader():
            if not owner:
                raise CloudError("No indexed knowledge corpus")
            with connect(
                min(self.settings.upstream_timeout, deadline.remaining()),
                check_active=deadline.remaining,
            ) as vector_client:
                store = UpstashIndex(vector_client, retries=0)
                store.ensure_collection(owner, create=False)
                yield store

        provider = request.provider or "groq"
        trace = uuid4().hex[:12]

        def event(phase: str, outcome: str, **metadata):
            record = {
                "time": datetime.now(UTC).isoformat(),
                "trace": trace,
                "provider": provider,
                "phase": phase,
                "outcome": outcome,
                **metadata,
            }
            path = self.settings.conversation_db.with_suffix(".v2-diagnostics.jsonl")
            try:
                with self.diagnostics_lock:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if path.exists() and path.stat().st_size >= 256 * 1024:
                        path.replace(path.with_suffix(".jsonl.1"))
                    with path.open("a", encoding="utf-8") as log:
                        log.write(json.dumps(record, separators=(",", ":")) + "\n")
            except OSError:
                pass

        with httpx.Client(follow_redirects=False) as client:
            target = self.model_target(client, environment(), provider)
            try:
                answer, response = converse(
                    request.message,
                    request.continuity,
                    messages,
                    names,
                    reader,
                    target,
                    self.model_budget,
                    deadline.remaining,
                    self.settings.upstream_timeout,
                    event,
                )
            except TurnFailure as exc:
                event("turn", exc.code, reason=exc.reason)
                if exc.code == "rate_limit":
                    raise ApiError(
                        429,
                        "provider_rate_limit",
                        "The selected provider is busy or has reached its quota.",
                        exc.retry_after,
                    ) from None
                if exc.code == "timeout":
                    raise ApiError(
                        504, "provider_timeout", "The selected provider timed out."
                    ) from None
                if exc.code in {
                    "authentication",
                    "billing",
                    "configuration",
                    "connection",
                    "unavailable",
                    "model_unavailable",
                }:
                    messages = {
                        "authentication": "The selected provider rejected its credentials.",
                        "billing": "The selected provider requires billing or other eligibility.",
                        "configuration": "The selected provider is not configured for free access.",
                        "connection": "The connection to the selected provider failed.",
                        "model_unavailable": "The selected provider does not offer this model.",
                        "unavailable": "The selected provider is temporarily unavailable.",
                    }
                    raise ApiError(503, f"provider_{exc.code}", messages[exc.code]) from None
                if exc.code == "output_limit":
                    raise ApiError(
                        502,
                        "output_limit",
                        f"The provider reached its output limit. Reference {trace}.",
                    ) from None
                raise ApiError(
                    502,
                    "generation_failed",
                    f"The provider did not return a valid turn. Reference {trace}.",
                ) from None
        deadline.remaining()
        result = ChatResponse(answer=answer, **response.model_dump())
        if snapshot is not None:
            event("persistence", "starting")
            try:
                user, assistant = self.conversations.append_turn(
                    snapshot,
                    question=request.message,
                    effective_query=request.message,
                    continuity=request.continuity,
                    answer=answer,
                    status=response.status,
                    response_json=response.model_dump_json(),
                    check_active=deadline.remaining,
                )
            except (ApiError, ConversationError, sqlite3.Error, OSError) as exc:
                event("persistence", "failed", reason=type(exc).__name__)
                raise
            result = ChatResponse.model_validate(
                {
                    **result.model_dump(),
                    "conversation_id": snapshot.id,
                    "user_message_id": user.id,
                    "assistant_message_id": assistant.id,
                }
            )
        event("turn", "ok", persisted=snapshot is not None)
        return result

    def chat(self, request: ChatRequest, deadline: Deadline) -> ChatResponse:
        if self.settings.engine == "v2":
            return self._model_chat(request, deadline)
        if request.provider is not None:
            raise ApiError(422, "unsupported_provider_selection", "Select a provider in V2 mode.")
        try:
            owner, names = registry(self.settings.knowledge_db)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            raise ApiError(
                503, "knowledge_unavailable", "The knowledge registry is unavailable."
            ) from None
        settings = RagSettings(timeout=self.settings.upstream_timeout)
        with httpx.Client(follow_redirects=False) as client:
            try:
                targets = qualified_targets(client, environment())
            except ValueError:
                raise ApiError(
                    503, "provider_unavailable", "The configured inference provider is unavailable."
                ) from None

            def answer(question: str, scope: str | None) -> RagResult:
                deadline.remaining()
                query = prepare(names, question, requested=scope)
                rag = cloud_answer(
                    query,
                    owner,
                    targets,
                    DEFAULT_LIMITS,
                    settings,
                    names,
                    remaining=deadline.remaining,
                ).rag
                _check_rag(rag)
                return rag

            if request.conversation_id is None:
                return _public_answer(answer(request.message, request.continuity))
            turn = ask_turn(
                self.conversations,
                str(request.conversation_id),
                request.message,
                names,
                answer,
                requested=request.continuity,
                check_active=deadline.remaining,
            )
        identifiers = {
            "conversation_id": turn.conversation_id,
            "user_message_id": turn.user_message_id,
            "assistant_message_id": turn.assistant_message_id,
        }
        if turn.rag is None:
            return ChatResponse(
                answer=turn.answer,
                **AssistantResponse.needs_clarification(turn.answer).model_dump(),
                **identifiers,
            )
        result = _public_answer(turn.rag)
        return ChatResponse.model_validate({**result.model_dump(), **identifiers})
