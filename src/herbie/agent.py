"""Bounded, read-only evidence planning around the established RAG pipeline."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from time import perf_counter

from herbie.agent_planning import QuestionPart, covers, question_parts, select_passages
from herbie.agent_tools import (
    KnowledgeLookup,
    Registry,
    SourceInspection,
    inspect_source,
    lookup_knowledge,
)
from herbie.llm import ErrorInfo, GenerationRequest, GenerationResult, Target, generate
from herbie.query_resolution import MEDIUM, WORDS, Identity, normalize
from herbie.rag import RagResult, RagSettings, ground, mark_answer
from herbie.retrieval import Passage, RetrievalResult, prepare
from herbie.vector_store import VectorReader


@dataclass(frozen=True)
class AgentLimits:
    searches: int = 3
    generation_requests: int = 3
    candidates: int = 20
    passages: int = 6

    def __post_init__(self) -> None:
        if any(
            type(value) is not int
            for value in (self.searches, self.generation_requests, self.candidates, self.passages)
        ):
            raise ValueError("Agent limits must be integers")
        if not 1 <= self.searches <= 3 or not 1 <= self.generation_requests <= 4:
            raise ValueError("Choose 1–3 corpus searches and 1–4 generation requests")
        if not 1 <= self.passages <= min(8, self.candidates) or self.candidates > 50:
            raise ValueError("Choose 1–8 passages and a candidate pool up to 50")


DEFAULT_LIMITS = AgentLimits()
DEFAULT_SETTINGS = RagSettings()


@dataclass(frozen=True)
class SearchStep:
    query: str
    focus_entity_id: str | None
    metadata_filter: str | None
    status: str
    chunk_ids: tuple[str, ...]
    error: str | None = None
    round: int = 0
    part: int | None = None
    reason: str = "initial"
    tool: str = "knowledge_retrieval"


@dataclass(frozen=True)
class AgentRun:
    rag: RagResult
    limits: AgentLimits
    searches: tuple[SearchStep, ...] = ()
    schema_version: int = 1
    parts: tuple[QuestionPart, ...] = ()
    sources: tuple[SourceInspection, ...] = ()
    search_stop: str = "preflight_failure"


@dataclass(frozen=True)
class AgentPlan:
    parts: tuple[QuestionPart, ...]
    clarification: str | None


def _record(result, *, focus=None, round_number=0, part=None, reason="initial") -> SearchStep:
    return SearchStep(
        result.search_query,
        focus,
        result.metadata_filter,
        result.status,
        tuple(item.chunk_id for item in result.passages),
        result.error,
        round_number,
        part,
        reason,
    )


@dataclass(frozen=True)
class Refinement:
    lookup: RetrievalResult
    part: QuestionPart
    reason: str
    focus: str | None = None


def _identity_names(query: RetrievalResult) -> Registry:
    names = {}
    for mention in query.mentions:
        names[tuple(WORDS.findall(mention.name.casefold()))] = mention.candidates
    for entity in query.resolved_entities:
        name = entity.title.split(" (", 1)[0]
        names.setdefault(tuple(WORDS.findall(name.casefold())), (entity,))
    return names


def _clarification(query: RetrievalResult, parts: tuple[QuestionPart, ...]) -> str | None:
    mentions = (*query.mentions, *(m for part in parts for m in part.mentions))
    ambiguous = [m.name for m in mentions if m.status != "resolved"]
    if ambiguous:
        return f"Which character or version do you mean by {ambiguous[0]}?"
    requested = query.continuity.explicit_filter
    if requested in MEDIUM and any(
        part.continuity.media and requested not in part.continuity.media for part in parts
    ):
        return "Which continuity should this question use?"
    if (
        requested
        and requested.startswith("Earth-")
        and any(any(value != requested for value in part.continuity.universes) for part in parts)
    ):
        return "Which universe should this question use?"
    return None


def plan_agent(query: RetrievalResult, names: Registry) -> AgentPlan:
    parts = question_parts(query, names)
    return AgentPlan(parts, _clarification(query, parts))


def _subject_search(query: RetrievalResult, entity: Identity) -> RetrievalResult | None:
    name = entity.title.split(" (", 1)[0]
    try:
        text = normalize(f"{query.normalized_query} Focus character or topic: {name}.")
    except ValueError:
        return None
    return replace(query, search_query=text)


def _part_search(
    query: RetrievalResult, part: QuestionPart, names: Registry, *, keywords: bool = False
) -> RetrievalResult | None:
    anchors = " ".join(subject.title.split(" (", 1)[0] for subject in part.subjects)
    text = f"{anchors} {' '.join(part.keywords)}" if keywords else part.text
    if not keywords and not part.mentions and anchors:
        text = f"{text} {anchors}"
    try:
        requested = part.continuity.explicit_filter
        if keywords and requested is None:
            if len(part.continuity.universes) == 1:
                requested = part.continuity.universes[0]
            elif len(part.continuity.media) == 1:
                requested = part.continuity.media[0]
        focused = prepare(
            names, text, requested=requested, mode=query.mode, fusion=query.fusion or "rrf"
        )
    except ValueError:
        return None
    if query.metadata_filter and not focused.metadata_filter:
        return replace(focused, metadata_filter=query.metadata_filter, continuity=query.continuity)
    return focused


def _refinements(
    query: RetrievalResult, parts: tuple[QuestionPart, ...], pool: list[Passage], names: Registry
) -> list[Refinement]:
    options: list[Refinement] = []
    if len(parts) == 1:
        for entity in query.resolved_entities:
            if not any(p.entity_id == entity.entity_id for p in pool):
                lookup = _subject_search(query, entity)
                if lookup is not None:
                    options.append(
                        Refinement(lookup, parts[0], "missing_subject", entity.entity_id)
                    )
        return options
    missing = [part for part in parts if not any(covers(part, p) for p in pool)]
    for use_keywords in (False, True):
        for part in missing:
            lookup = _part_search(query, part, names, keywords=use_keywords)
            if lookup is not None:
                options.append(
                    Refinement(
                        lookup,
                        part,
                        "keyword_refinement" if use_keywords else "uncovered_part",
                        part.subjects[0].entity_id if len(part.subjects) == 1 else None,
                    )
                )
    return options


def _fingerprint(query: RetrievalResult) -> tuple:
    return (
        query.search_query.casefold().strip("?.! "),
        query.metadata_filter,
        query.continuity.explicit_filter,
        query.mode,
        query.fusion,
    )


def _search(
    reader: VectorReader,
    query: RetrievalResult,
    limits: AgentLimits,
    parts: tuple[QuestionPart, ...],
    names: Registry,
) -> tuple[RetrievalResult, tuple[SearchStep, ...], str]:
    result = lookup_knowledge(reader, KnowledgeLookup(query, limits.candidates, limits.passages))
    steps = [_record(result)]
    if result.status == "technical_failure":
        return result, tuple(steps), "primary_failure"

    pool = {passage.chunk_id: passage for passage in result.passages}
    queried = {_fingerprint(result)}
    stop = "evidence_selected"
    while True:
        next_lookup = next(
            (
                candidate
                for candidate in _refinements(result, parts, list(pool.values()), names)
                if _fingerprint(candidate.lookup) not in queried
            ),
            None,
        )
        if next_lookup is None:
            stop = "evidence_selected" if pool else "insufficient_evidence"
            break
        if len(steps) >= limits.searches:
            stop = "search_budget"
            break
        queried.add(_fingerprint(next_lookup.lookup))
        focused = lookup_knowledge(
            reader,
            KnowledgeLookup(next_lookup.lookup, limits.candidates, limits.passages),
        )
        steps.append(
            _record(
                focused,
                focus=next_lookup.focus,
                round_number=len(steps),
                part=next_lookup.part.number,
                reason=next_lookup.reason,
            )
        )
        result.warnings.extend(w for w in focused.warnings if w not in result.warnings)
        if focused.status == "technical_failure":
            stop = "refinement_failure"
            if not pool:
                result.status, result.error = focused.status, focused.error
            else:
                result.warnings.append(
                    "A focused corpus search failed. Retained evidence is partial."
                )
            break
        for passage in focused.passages:
            original = pool.setdefault(passage.chunk_id, passage)
            if (
                original.content != passage.content
                or original.provenance != passage.provenance
                or original.entity_id != passage.entity_id
                or original.revision_id != passage.revision_id
                or original.continuity != passage.continuity
            ):
                warning = (
                    "A repeated chunk changed across searches. Retained the first validated record."
                )
                if warning not in result.warnings:
                    result.warnings.append(warning)

    if pool:
        # Preserve single-question search order when no supplemental evidence was added.
        if len(parts) > 1 or len(pool) > len(result.passages):
            selected = select_passages(parts, list(pool.values()), limits.passages)
            result.passages = [replace(p, rank=i) for i, p in enumerate(selected, start=1)]
        result.status = "ok"
    return result, tuple(steps), stop


def _generator(
    targets: Sequence[Target], limit: int
) -> Callable[[GenerationRequest], GenerationResult]:
    remaining = limit

    def generate_with_budget(request: GenerationRequest) -> GenerationResult:
        nonlocal remaining
        if remaining == 0:
            return GenerationResult(
                status="failed",
                content=None,
                provider=None,
                model=None,
                usage=None,
                usage_complete=False,
                latency_ms=0,
                attempts=(),
                output_mode=request.mode,
                validation_status="not_run",
                error=ErrorInfo(
                    "agent_generation_budget", "The generation request limit was reached"
                ),
            )
        response = generate(request, targets[:remaining], retries=0)
        remaining -= sum(attempt.requested for attempt in response.attempts)
        return response

    return generate_with_budget


def run_agent(
    query: RetrievalResult,
    reader: VectorReader | None,
    targets: Sequence[Target],
    *,
    limits: AgentLimits = DEFAULT_LIMITS,
    settings: RagSettings = DEFAULT_SETTINGS,
    prior_retrieval_requests: int = 0,
    prior_retrieval_ms: float = 0,
    names: Registry | None = None,
    plan: AgentPlan | None = None,
) -> AgentRun:
    started = perf_counter()
    registry = _identity_names(query) if names is None else names
    plan = plan or plan_agent(query, registry)
    parts = plan.parts
    if clarification := plan.clarification:
        rag = RagResult(
            replace(query, passages=[], warnings=list(query.warnings)),
            retrieval_requests=prior_retrieval_requests,
            total_requests=prior_retrieval_requests,
            retrieval_ms=prior_retrieval_ms,
            total_ms=round(prior_retrieval_ms + (perf_counter() - started) * 1000, 2),
        )
        mark_answer(rag, "ambiguous")
        rag.answer = clarification
        return AgentRun(rag, limits, parts=parts, search_stop="clarification")
    if reader is None:
        raise ValueError("A corpus reader is required for this plan")
    result, searches, stop = _search(reader, query, limits, parts, registry)
    rag = ground(
        result,
        _generator(targets, limits.generation_requests),
        settings,
        retrieval_ms=round(prior_retrieval_ms + (perf_counter() - started) * 1000, 2),
        retrieval_requests=prior_retrieval_requests + len(searches),
    )
    return AgentRun(
        rag,
        limits,
        searches,
        parts=parts,
        sources=tuple(inspect_source(passage) for passage in result.passages),
        search_stop=stop,
    )
