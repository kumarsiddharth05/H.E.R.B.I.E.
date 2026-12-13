"""Adapt grounded agent results to the public API without exposing traces or credentials."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Event, Lock
from time import monotonic
from uuid import uuid4
from herbie.subject_discovery import discover_subjects
import httpx
from herbie.subject_knowledge import enrich_context

from herbie.agent import DEFAULT_LIMITS
from herbie.agent_runtime import cloud_answer, qualified_targets
from herbie.api_models import (
    ApiSettings,
    Capabilities,
    ChatRequest,
    ChatResponse,
    ProviderModelOption,
    ProviderName,
    ProviderOption,
    ReadinessChecks,
    ReadinessResponse,
)
from herbie.assistant_response import AssistantResponse, FrameworkStage
from herbie.chat import ask_turn
from herbie.conversation import ConversationError, ConversationStore
from herbie.editorial_images import plan_images, select_images
from herbie.image_search import VisualSubject
from herbie.llm import Target
from herbie.llm_config import configured_targets, environment
from herbie.llm_providers import OVH_FREE_OLALA, InferbaseProvider, OvhFreeProvider
from herbie.model_first import ProviderBudget, TurnFailure, converse
from herbie.provider_registry import (
    BASELINE_MODELS,
    MODELS,
    ROUTES,
    Evidence,
    credential_fingerprint,
    qualification,
    save_evidence,
    v2_environment,
)
from herbie.query_resolution import registry, with_marvel_registry
from herbie.rag import RagResult, RagSettings
from herbie.response_framework import finalize_framework, prepare_framework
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
        self.progress: Callable[[str], None] = lambda _: None
        self.preview: Callable[[str], None] | None = None
        self.close_stream: Callable[[], None] | None = None

    def stop(self) -> None:
        self.cancelled.set()
        if close := self.close_stream:
            try:
                close()
            except (httpx.HTTPError, OSError):
                pass

    def register_stream(self, close: Callable[[], None] | None) -> None:
        self.close_stream = close
        if close and self.cancelled.is_set():
            self.stop()
            self.remaining()

    def remaining(self) -> float:
        seconds = self.ends_at - monotonic()
        if self.cancelled.is_set():
            raise ApiError(409, "request_cancelled", "The turn was cancelled.")
        if seconds <= 0:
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
        self.active_conversations: set[str] = set()
        self.provider_observations: dict[tuple[str, str], dict] = {}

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
    def model_target(
        client: httpx.Client,
        env: dict[str, str],
        provider: ProviderName,
        model: str | None = None,
    ) -> Target:

        route = ROUTES[provider]
        selected = model or route.model

        evidence = qualification(env, provider, selected)

        target = Target(
            provider,
            selected,
            configuration_issue=route.reason,
        )

        if not route.integrated or selected not in route.models:
            return target

        if evidence and evidence.failure == "billing":
            return Target(
                provider,
                selected,
                configuration_issue=(
                    "Provider reported a billing restriction."
                ),
            )

        pair = f"{provider}:{selected}"

        free = bool(
            evidence
            and evidence.free_confirmed
            and evidence.authenticated
            and evidence.model_available
        )

        # OVHcloud remains restricted to its anonymous route.
        if provider == "ovhcloud":
            return (
                Target(provider, selected, OvhFreeProvider(client))
                if selected == OVH_FREE_OLALA
                else target
            )

        # Inferbase requires confirmed managed-only allocation.
        if provider == "inferbase":
            if not (
                evidence
                and free
                and evidence.managed_no_fallback
            ):
                return target

            key = env.get(route.keys[0], "").strip()

            if (
                not key
                or not key.isascii()
                or not key.isprintable()
                or any(c.isspace() for c in key)
            ):
                return target

            return Target(
                provider,
                selected,
                InferbaseProvider(client, key),
            )

        # OpenRouter must use an explicitly free model.
        if provider == "openrouter":
            free = free and selected.endswith(":free")

        # Never substitute an allowlist entry for free-tier evidence.
        if not free:
            return Target(
                provider,
                selected,
                configuration_issue=(
                    "Current credentials require valid "
                    "free-tier qualification evidence."
                ),
            )

        mapped = v2_environment(env, provider)

        required_keys = (
            route.keys[:1]
            if provider == "groq"
            else route.keys
        )

        if not all(
            mapped.get(key, "").strip()
            for key in required_keys
        ):
            return Target(
                provider,
                selected,
                configuration_issue="Missing provider credentials.",
            )

        # Enable only the explicitly selected, qualified free route.
        mapped["HERBIE_LLM_FREE_TARGETS"] = pair

        return configured_targets(
            client,
            mapped,
            provider=provider,
            model=selected,
            fallback=False,
            v3_models=(provider, selected) in MODELS,
        )[0]


    def capabilities(self) -> Capabilities:
        result = Capabilities(engine=self.settings.engine)
        if self.settings.engine != "v2":
            return result
        env = environment()
        with httpx.Client(follow_redirects=False) as client:
            for provider, route in ROUTES.items():
                configured = provider == "ovhcloud" or all(
                    v2_environment(env, provider).get(k) for k in route.keys[:1]
                )
                if provider == "cloudflare":
                    configured = configured and bool(env.get("CLOUDFLARE_ACCOUNT_ID"))
                runtime_cooldown = self.model_budget.cooldown(provider)
                models = []
                for selected in route.models:
                    target = (
                        self.model_target(client, env, provider)
                        if selected == route.model
                        else self.model_target(client, env, provider, selected)
                    )
                    evidence = qualification(env, provider, selected)
                    profile = MODELS.get((provider, selected))
                    qualified = bool(
                        evidence
                        and (
                            evidence.application_qualified
                            or ((provider, selected) in BASELINE_MODELS and evidence.compatible)
                        )
                    )
                    cooldown = max(runtime_cooldown, evidence.cooldown() if evidence else 0)
                    with self.diagnostics_lock:
                        seen = self.provider_observations.get((provider, selected), {}).copy()
                    failure = seen.get("failure", evidence.failure if evidence else None)
                    available = target.adapter is not None
                    verified = qualified if profile else bool(evidence and evidence.compatible)
                    if provider == "ovhcloud" and selected != OVH_FREE_OLALA:
                        status, reason = "billing_required", route.reason
                    elif cooldown or failure == "rate_limit":
                        status = "rate_limited"
                        reason = (
                            "Wait for the provider cooldown."
                            if cooldown
                            else "The last attempt was rate-limited. You can retry manually."
                        )
                    elif not configured or failure == "authentication":
                        status = "authentication_required"
                        reason = (
                            "The provider rejected this credential."
                            if failure == "authentication"
                            else "Configure the provider credential in the local environment."
                        )
                    elif failure == "billing":
                        status = "billing_required"
                        reason = "Provider reported a billing restriction."
                    elif failure in {"unavailable", "timeout", "connection", "model_unavailable"}:
                        status = "temporarily_unavailable"
                        reason = (
                            "The last provider attempt failed. You can retry or switch manually."
                        )
                    elif available and qualified:
                        status, reason = "ready", ""
                    elif available and profile:
                        status, reason = "ready", ""
                    else:
                        status = "unverified"
                        reason = (
                            target.configuration_issue
                            or "Manual trial on the confirmed free route."
                        )
                    _, compose_timeout = self.settings.model_timeouts.get(
                        f"{provider}:{selected}",
                        (profile.timeout, profile.compose_timeout or profile.timeout)
                        if profile
                        else (self.settings.upstream_timeout, self.settings.upstream_timeout),
                    )
                    models.append(
                        ProviderModelOption(
                            id=selected,
                            label=profile.label if profile else None,
                            standalone_verified=profile is not None,
                            standalone_latency_seconds=profile.latency if profile else None,
                            application_qualified=qualified,
                            experimental=bool(profile and profile.experimental),
                            reasoning_control=profile.reasoning or None if profile else None,
                            decide_tokens=None,
                            compose_tokens=profile.compose if profile else None,
                            stage_timeout_seconds=min(
                                compose_timeout, self.settings.upstream_timeout
                            ),
                            compose_timeout_seconds=min(
                                compose_timeout, self.settings.upstream_timeout
                            ),
                            upstream_streaming=bool(profile and profile.streaming),
                            returned_model=seen.get("returned_model"),
                            available=available
                            and cooldown == 0
                            and status not in {"authentication_required", "billing_required"},
                            availability_state=status,
                            reason=reason,
                            cooldown_seconds=cooldown,
                            routing_mode=profile.routing if profile else route.routing_mode,
                            compatibility="verified" if verified else "unverified",
                            answer_quality=(
                                evidence.answer_quality
                                if evidence and evidence.answer_quality
                                else "review_required"
                                if evidence and evidence.conversation is False
                                else "unverified"
                            ),
                            free_confirmed=available,
                            authenticated=evidence.authenticated if evidence else None,
                            model_available=evidence.model_available if evidence else None,
                            structured_routing=seen.get(
                                "decide", evidence.decide if evidence else None
                            ),
                            natural_language=seen.get(
                                "compose", evidence.compose if evidence else None
                            ),
                            recent_failure=failure,
                            last_latency_ms=seen.get(
                                "latency_ms", evidence.latency_ms if evidence else None
                            ),
                            quota_headers=seen.get(
                                "quota_headers", evidence.quota_headers if evidence else {}
                            ),
                        )
                    )
                default = models[0]
                result.providers.append(
                    ProviderOption(
                        id=provider,
                        label=route.label,
                        model=route.model,
                        models=models,
                        available=default.available,
                        availability_state=default.availability_state,
                        configured=configured,
                        qualification="manual_preview"
                        if provider == "cloudflare"
                        else "qualified"
                        if default.compatibility == "verified"
                        else "blocked",
                        cooldown_seconds=default.cooldown_seconds,
                        authenticated=default.authenticated,
                        model_available=default.model_available,
                        free_confirmed=default.free_confirmed,
                        structured_routing=default.structured_routing,
                        natural_language=default.natural_language,
                        reasoning_efforts=route.reasoning,
                        quota_headers=default.quota_headers,
                        last_latency_ms=default.last_latency_ms,
                        last_failure=default.recent_failure,
                        reason=default.reason,
                    )
                )
        return result

    def _model_chat(self, request: ChatRequest, deadline: Deadline) -> ChatResponse:
        snapshot, messages = None, []
        if request.conversation_id is not None:
            snapshot, messages = self.conversations.read(str(request.conversation_id), limit=50)
        replaced = str(request.regenerate_message_id) if request.regenerate_message_id else None
        regeneration_user = None
        if replaced:
            if (
                not snapshot
                or len(messages) < 2
                or messages[-1].id != replaced
                or (messages[-1].role, messages[-2].role) != ("assistant", "user")
                or messages[-2].text != request.message
            ):
                raise ApiError(
                    409, "stale_answer", "Only the latest saved answer can be regenerated."
                )
            regeneration_user = messages[-2]
            messages = messages[:-2]
        scope = regeneration_user.continuity if regeneration_user else request.continuity

        try:
            owner, names = registry(self.settings.knowledge_db)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            owner, names = None, {}

        names = with_marvel_registry(names)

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
        selected = request.model or ROUTES[provider].model
        trace = uuid4().hex[:12]
        phases: set[str] = set()

        def event(phase: str, outcome: str, **metadata):
            if outcome == "started" and phase in {"decide", "retrieval", "compose", "validation"}:
                deadline.progress(phase)
            record = {
                "time": datetime.now(UTC).isoformat(),
                "trace": trace,
                "conversation_id": snapshot.id if snapshot else None,
                "provider": provider,
                "model": selected,
                "phase": phase,
                "outcome": outcome,
                **metadata,
            }
            if outcome == "ok":
                phases.add(phase)
            path = self.settings.conversation_db.with_suffix(".v2-diagnostics.jsonl")
            try:
                with self.diagnostics_lock:
                    observed = self.provider_observations.setdefault((provider, selected), {})
                    if metadata.get("provider_http_status") is not None:
                        observed.update(
                            latency_ms=metadata.get("latency_ms"),
                            quota_headers=metadata.get("quota_headers", {}),
                        )
                        if returned := metadata.get("returned_model"):
                            observed["returned_model"] = returned
                    if phase in {"decide", "compose"} and outcome in {"ok", "partial_output"}:
                        observed[phase] = True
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
            env = environment()
            evidence = qualification(env, provider, selected)
            if evidence and (wait := evidence.cooldown()):
                raise ApiError(429, "provider_rate_limit", "The provider cooldown is active.", wait)
            target = (
                self.model_target(client, env, provider, selected)
                if request.model
                else self.model_target(client, env, provider)
            )
            if target.adapter is None:
                event("turn", "configuration")
                raise ApiError(
                    503,
                    "provider_configuration",
                    target.configuration_issue or "The selected provider is not configured.",
                )
            model_key = (provider, selected)
            proof = evidence or Evidence(
                model=selected,
                credential_fingerprint=credential_fingerprint(env, provider),
                free_confirmed=True,
            )

            use_images = self.settings.editorial_images and deadline.remaining() > 4
            framework_state = None
            image_tasks = {}

            def prepare_turn(data, evidence_map):
                nonlocal framework_state, image_tasks

                discovered = discover_subjects(
                    request.message,
                    names,
                    medium=data.get("required_segment_continuity"),
                    budget=min(
                        3.0,
                        max(0.0, deadline.remaining() - 5.0)
                    ),
                )

                primary = data.setdefault("primary_entities", [])
                existing_ids = {
                    item["entity_id"] for item in primary
                }

                for subject in discovered:
                    if subject["entity_id"] not in existing_ids:
                        primary.append(subject)
                        existing_ids.add(subject["entity_id"])

                event(
                    "discovery",
                    "complete",
                    discovered=len(discovered),
                )
                added_passages = enrich_context(
                    request.message,
                    discovered,
                    data,
                    evidence_map,
                    budget=min(
                        4.0,
                        max(0.0, deadline.remaining() - 8.0)
                    ),
                )

                event(
                    "dynamic_knowledge",
                    "complete" if added_passages else "unavailable",
                    passages=added_passages,
                    total_evidence=len(evidence_map),
                )
                framework_state = prepare_framework(
                    request.message,
                    data,
                    evidence_map
                )
                event(
                    "framework",
                    "prepared",
                    subjects=len(framework_state.primary_subjects),
                    structured_facts=len(framework_state.facts),
                    sourced_relationships=len(framework_state.relationships),
                )
                if use_images:
                    identities = (
                        framework_state.primary_subjects or framework_state.contextual_subjects
                    )
                    visual_subjects = [
                        (
                            item.name,
                            VisualSubject(
                                item.name,
                                entity_id=item.entity_id,
                                continuity=framework_state.continuity or item.continuity,
                            ),
                        )
                        for item in identities
                    ]
                    image_tasks = plan_images(
                        request.message,
                        (),
                        scope,
                        messages,
                        env.get("HERBIE_WIKIMEDIA_CONTACT", ""),
                        names=names,
                        env=env,
                        provider=self.settings.image_provider,
                        database=self.settings.conversation_db,
                        event=event,
                        prepared_subjects=visual_subjects,
                    )

            try:
                answer, response = converse(
                    request.message,
                    scope,
                    messages,
                    names,
                    reader,
                    target,
                    self.model_budget,
                    deadline.remaining,
                    self.settings.upstream_timeout,
                    event,
                    # Framework responses are finalized as a whole; raw provider
                    # fragments are never exposed through chat progress.
                    stream_preview=None,
                    register_stream=(
                        deadline.register_stream if request.progress_id is not None else None
                    ),
                    stage_timeouts=self.settings.model_timeouts.get(f"{provider}:{selected}"),
                    on_context=prepare_turn,
                )
            except ApiError as exc:
                event("turn", exc.code)
                raise
            except TurnFailure as exc:
                if exc.code == "billing" and model_key in MODELS:
                    try:
                        save_evidence(
                            env, provider, proof.model_copy(update={"failure": "billing"})
                        )
                    except (OSError, ValueError):
                        event("qualification", "storage_error")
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
                        504,
                        "provider_timeout",
                        "The selected provider timed out. You can retry or switch models. "
                        f"Reference {trace}.",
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
        framework_degraded = framework_state is None
        if use_images and response.v2 and not response.abstained:
            response.v2.illustrations = select_images(
                image_tasks, answer, max(0, deadline.remaining() - 0.25), request.message
            )
            unfinished = any(not future.done() for future in image_tasks.values())
            if not image_tasks:
                visual_outcome = FrameworkStage(
                    status="not_applicable", reason="no_resolved_visual_subjects"
                )
            elif unfinished:
                visual_outcome = FrameworkStage(status="unavailable", reason="turn_deadline")
            elif response.v2.illustrations:
                visual_outcome = FrameworkStage(status="completed")
            else:
                visual_outcome = FrameworkStage(status="unavailable", reason="no_eligible_assets")
        else:
            visual_outcome = FrameworkStage(
                status="not_applicable" if not use_images else "unavailable",
                reason=None if not use_images else "response_not_eligible",
            )
        if framework_state is not None:
            try:
                response.framework = finalize_framework(
                    framework_state,
                    response,
                    response.v2.illustrations if response.v2 else [],
                    visual_outcome=visual_outcome,
                )
                framework_degraded = response.framework.completion_outcome != "completed" or any(
                    stage.status in {"failed", "unavailable"}
                    for stage in response.framework.stage_outcomes.values()
                )
                event(
                    "framework",
                    "degraded" if framework_degraded else "complete",
                    completion_outcome=response.framework.completion_outcome,
                )
            except (KeyError, TypeError, ValueError, StopIteration) as exc:
                framework_degraded = True
                event("framework", "failed", reason=type(exc).__name__)
        deadline.remaining()
        result = ChatResponse(answer=answer, **response.model_dump())
        if snapshot is not None:
            event("persistence", "starting")
            try:
                if regeneration_user is not None and replaced:
                    self.conversations.replace_latest_answer(
                        snapshot,
                        replaced,
                        answer=answer,
                        status=response.status,
                        response_json=response.model_dump_json(),
                        check_active=deadline.remaining,
                    )
                    user_id, assistant_id = regeneration_user.id, replaced
                else:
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
                    user_id, assistant_id = user.id, assistant.id
            except (ApiError, ConversationError, sqlite3.Error, OSError) as exc:
                event("persistence", "failed", reason=type(exc).__name__)
                raise
            result = ChatResponse.model_validate(
                {
                    **result.model_dump(),
                    "conversation_id": snapshot.id,
                    "user_message_id": user_id,
                    "assistant_message_id": assistant_id,
                }
            )
        if model_key in MODELS and (not evidence or not evidence.application_qualified):
            complete_turn = (
                "compose" in phases
                and response.v2
                and not response.v2.incomplete
                and not response.abstained
            )
            if complete_turn:
                try:
                    save_evidence(
                        env,
                        provider,
                        proof.model_copy(
                            update={
                                "credential_fingerprint": credential_fingerprint(env, provider),
                                "free_confirmed": True,
                                "application_qualified": True,
                                "compose": True,
                                "conversation": True,
                                "authenticated": True,
                                "model_available": True,
                                "failure": None,
                            }
                        ),
                    )
                    event("qualification", "qualified")
                except (OSError, ValueError):
                    event("qualification", "storage_error")
            else:
                event("qualification", "pending", reason="no_complete_generation_turn")
        event(
            "turn",
            "ok",
            persisted=snapshot is not None,
            framework="degraded" if framework_degraded else "complete",
        )
        return result

    def chat(self, request: ChatRequest, deadline: Deadline) -> ChatResponse:
        if self.settings.engine == "v2":
            if request.conversation_id is None:
                return self._model_chat(request, deadline)
            key = str(request.conversation_id)
            with self.diagnostics_lock:
                if key in self.active_conversations:
                    raise ApiError(
                        409, "turn_in_progress", "A turn is already active in this conversation."
                    )
                self.active_conversations.add(key)
            try:
                return self._model_chat(request, deadline)
            finally:
                with self.diagnostics_lock:
                    self.active_conversations.remove(key)
        if (
            request.provider is not None
            or request.model is not None
            or request.regenerate_message_id
        ):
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
