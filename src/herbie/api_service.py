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
from herbie.llm import Target
from herbie.llm_config import configured_targets, environment
from herbie.model_first import ProviderBudget, TurnFailure, converse
from herbie.provider_registry import ROUTES, qualification, v2_environment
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
        self.provider_observations: dict[str, dict] = {}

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
                env = environment()
                targets = (
                    (self.model_target(client, env, provider) for provider in ROUTES)
                    if self.settings.engine == "v2"
                    else qualified_targets(client, env)
                )
                if any(target.adapter is not None for target in targets):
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
        route = ROUTES[provider]
        evidence = qualification(env, provider)
        if not route.integrated or (
            provider != "cloudflare" and not (evidence and evidence.qualified)
        ):
            return Target(provider, route.model, configuration_issue=route.reason)
        return configured_targets(
            client,
            v2_environment(env, provider),
            provider=provider,
            model=route.model,
            fallback=False,
        )[0]

    def capabilities(self) -> Capabilities:
        result = Capabilities(engine=self.settings.engine)
        if self.settings.engine == "v2":
            env = environment()
            with httpx.Client(follow_redirects=False) as client:
                for provider, route in ROUTES.items():
                    target = self.model_target(client, env, provider)
                    evidence = qualification(env, provider)
                    cooldown = self.model_budget.cooldown(provider)
                    with self.diagnostics_lock:
                        seen = self.provider_observations.get(provider, {}).copy()
                    configured = (
                        any(env.get(key) for key in route.keys)
                        if provider == "groq"
                        else all(env.get(key) for key in route.keys)
                    )
                    state = (
                        "manual_preview"
                        if provider == "cloudflare"
                        else (
                            "qualified"
                            if evidence and evidence.qualified
                            else "rejected"
                            if provider == "ovhcloud"
                            else "blocked"
                        )
                    )
                    failure = seen.get("failure", evidence.failure if evidence else None)
                    ready = target.adapter is not None
                    if cooldown:
                        availability = "quota_limited"
                        reason = "Provider cooldown is active."
                    elif failure in {"authentication", "billing", "model_unavailable"}:
                        availability = failure
                        reason = {
                            "authentication": "The last check rejected this credential.",
                            "billing": "The provider reported a billing restriction.",
                            "model_unavailable": "The provider did not offer the exact model.",
                        }[failure]
                    elif ready and failure in {"unavailable", "timeout", "connection"}:
                        availability = "temporarily_unavailable"
                        reason = "The most recent attempt failed. You may retry or switch manually."
                    else:
                        availability = (
                            "ready"
                            if ready
                            else "qualification_pending"
                            if configured
                            else "not_configured"
                        )
                        reason = target.configuration_issue or ""
                    result.providers.append(
                        ProviderOption(
                            id=provider,
                            label=route.label,
                            model=route.model,
                            available=ready
                            and cooldown == 0
                            and failure
                            not in {
                                "authentication",
                                "billing",
                                "model_unavailable",
                            },
                            availability_state=availability,
                            configured=configured,
                            qualification=state,
                            cooldown_seconds=cooldown,
                            authenticated=evidence.authenticated if evidence else None,
                            model_available=evidence.model_available if evidence else None,
                            free_confirmed=f"{provider}:{route.model}"
                            in {
                                entry.strip()
                                for entry in env.get("HERBIE_LLM_FREE_TARGETS", "").split(",")
                            }
                            and (
                                provider == "cloudflare"
                                or bool(evidence and evidence.free_confirmed)
                            ),
                            structured_routing=evidence.decide if evidence else None,
                            natural_language=evidence.compose if evidence else None,
                            reasoning_efforts=route.reasoning,
                            quota_headers=seen.get("quota_headers", {}),
                            last_latency_ms=seen.get(
                                "latency_ms", evidence.latency_ms if evidence else None
                            ),
                            last_failure=failure,
                            reason=reason,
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
                    observed = self.provider_observations.setdefault(provider, {})
                    if metadata.get("provider_http_status") is not None:
                        observed.update(
                            latency_ms=metadata.get("latency_ms"),
                            quota_headers=metadata.get("quota_headers", {}),
                        )
                    if phase == "turn":
                        observed["failure"] = None if outcome == "ok" else outcome
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if path.exists() and path.stat().st_size >= 256 * 1024:
                        path.replace(path.with_suffix(".jsonl.1"))
                    with path.open("a", encoding="utf-8") as log:
                        log.write(json.dumps(record, separators=(",", ":")) + "\n")
            except OSError:
                pass

        with httpx.Client(follow_redirects=False) as client:
            target = self.model_target(client, environment(), provider)
            if target.adapter is None:
                event("turn", "configuration")
                raise ApiError(
                    503,
                    "provider_configuration",
                    target.configuration_issue or "The selected provider is not configured.",
                )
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
