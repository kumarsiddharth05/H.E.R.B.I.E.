"""Adapt grounded agent results to the public API without exposing traces or credentials."""

import sqlite3
from threading import Event
from time import monotonic

import httpx

from herbie.agent import DEFAULT_LIMITS
from herbie.agent_runtime import cloud_answer, qualified_targets
from herbie.api_models import (
    ApiSettings,
    ChatRequest,
    ChatResponse,
    CitationResponse,
    ClaimResponse,
    ContinuityResponse,
    ReadinessChecks,
    ReadinessResponse,
)
from herbie.chat import ask_turn
from herbie.conversation import ConversationError, ConversationStore
from herbie.llm_config import environment
from herbie.query_resolution import registry
from herbie.rag import ABSTENTIONS, RagResult, RagSettings
from herbie.retrieval import prepare
from herbie.upstash_index import UpstashIndex, connect
from herbie.vector_store import CloudError


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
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
    return ChatResponse(
        status=rag.status,
        answer=rag.answer,
        continuity=ContinuityResponse.model_validate(rag.retrieval.continuity),
        clarification=rag.answer if rag.status == "ambiguous" else None,
        abstained=rag.status in ABSTENTIONS,
        claims=[ClaimResponse.model_validate(claim) for claim in rag.claims],
        citations=[
            CitationResponse(
                id=key,
                title=passage.provenance.get("title"),
                source_url=passage.source_url,
                revision_id=passage.revision_id,
                continuity=passage.continuity,
                section=passage.provenance.get("section"),
                license=passage.provenance.get("license"),
                license_url=passage.provenance.get("license_url"),
                attribution=passage.provenance.get("attribution"),
                attribution_url=passage.provenance.get("attribution_url"),
            )
            for key, passage in rag.citations.items()
        ],
        unanswered=rag.unanswered,
    )


class ApiService:
    def __init__(self, settings: ApiSettings):
        self.settings = settings
        self.conversations = ConversationStore(settings.conversation_db)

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

    def chat(self, request: ChatRequest, deadline: Deadline) -> ChatResponse:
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
                status="clarification_needed",
                answer=turn.answer,
                clarification=turn.answer,
                abstained=True,
                **identifiers,
            )
        result = _public_answer(turn.rag)
        return ChatResponse.model_validate({**result.model_dump(), **identifiers})
