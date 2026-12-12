"""Connect the existing bounded agent to its configured cloud services."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from time import perf_counter

import httpx

from herbie.agent import AgentLimits, AgentRun, plan_agent, run_agent
from herbie.agent_tools import Registry
from herbie.ask_cli import rag_targets
from herbie.llm import GenerationRequest, LLMProvider, ProviderResponse, Target, generate
from herbie.llm_config import DEFAULT_MODELS
from herbie.rag import RagSettings, ground
from herbie.retrieval import RetrievalResult
from herbie.upstash_index import UpstashIndex, connect
from herbie.vector_store import CloudError


def qualified_targets(
    client: httpx.Client,
    env: Mapping[str, str],
    *,
    provider: str | None = None,
    model: str | None = None,
    fallback: bool | None = None,
) -> tuple[Target, ...]:
    primary, *alternatives = rag_targets(
        client, env, provider=provider, model=model, fallback=fallback
    )
    return (
        primary,
        *(
            target
            for target in alternatives
            if target.provider == "groq" and target.model == DEFAULT_MODELS["groq"]
        ),
    )


@dataclass(frozen=True)
class _DeadlineProvider:
    adapter: LLMProvider
    remaining: Callable[[], float]

    def generate(self, model: str, request: GenerationRequest) -> ProviderResponse:
        remaining = self.remaining()
        return self.adapter.generate(
            model, replace(request, timeout=min(request.timeout, remaining))
        )


def cloud_answer(
    query: RetrievalResult,
    owner: str | None,
    targets: Sequence[Target],
    limits: AgentLimits,
    settings: RagSettings,
    names: Registry,
    *,
    remaining: Callable[[], float] | None = None,
) -> AgentRun:
    start = perf_counter()
    plan = plan_agent(query, names)
    if plan.clarification:
        return run_agent(
            query, None, targets, limits=limits, settings=settings, names=names, plan=plan
        )
    store = None
    try:
        if not owner:
            raise CloudError("SQLite has no indexed corpus ownership ID")
        if remaining is None:
            connection = connect(settings.timeout)
        else:
            connection = connect(min(settings.timeout, remaining()), check_active=remaining)
            targets = tuple(
                replace(target, adapter=_DeadlineProvider(target.adapter, remaining))
                if target.adapter is not None
                else target
                for target in targets
            )
        with connection as client:
            store = UpstashIndex(client, retries=0)
            store.ensure_collection(owner, create=False)
            return run_agent(
                query,
                store,
                targets,
                limits=limits,
                settings=settings,
                prior_retrieval_requests=store.request_count,
                prior_retrieval_ms=(perf_counter() - start) * 1000,
                names=names,
                plan=plan,
            )
    except CloudError as exc:
        query.status, query.error = "technical_failure", str(exc)
        rag = ground(
            query,
            lambda request: generate(request, ()),
            settings,
            retrieval_ms=(perf_counter() - start) * 1000,
            retrieval_requests=store.request_count if store else 0,
        )
        return AgentRun(rag, limits, parts=plan.parts)
