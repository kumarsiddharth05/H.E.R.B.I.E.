"""Resolve conversational references and pass only the current question to RAG."""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from herbie.assistant_response import AssistantResponse
from herbie.conversation import ConversationStore, HistoryBudget, StoredMessage
from herbie.query_resolution import (
    MEDIUM,
    UNIVERSE,
    WORDS,
    Identity,
    Mention,
    continuity,
    normalize,
    resolve,
)
from herbie.rag import RagResult, question_for_generation

PRONOUN = re.compile(r"\b(?:he|she|they|him|her|them|his|hers|their|theirs)\b", re.IGNORECASE)
ELLIPTICAL = re.compile(
    r"^(?:and|also)\s+(?:what|how|when|where|why|did|does|was)\b", re.IGNORECASE
)
TOPIC_SWITCH = re.compile(r"^(?:what about|how about|and)\s+", re.IGNORECASE)
SCOPE_WORDS = {"and", "also", "now", "instead", "what", "how", "about", "in", "on", "the", "for"}
DEFAULT_HISTORY = HistoryBudget()


@dataclass(frozen=True)
class Followup:
    original_query: str
    query: str | None
    continuity: str | None
    based_on: str | None = None
    clarification: str | None = None


@dataclass(frozen=True)
class ChatTurn:
    conversation_id: str
    user_message_id: str
    assistant_message_id: str
    status: str
    answer: str
    resolution: Followup
    rag: RagResult | None
    schema_version: int = 1


def _without_scope(query: str) -> str:
    for pattern in (*MEDIUM.values(), UNIVERSE):
        query = re.sub(
            r"\b(?:(?:in|on|for)\s+(?:the\s+)?)?" + pattern.pattern,
            " ",
            query,
            flags=re.IGNORECASE,
        )
    return re.sub(r"\s+([?.!,])", r"\1", " ".join(query.split()))


def _topics(mentions: tuple[Mention, ...]) -> dict[str, Mention]:
    return {
        mention.candidates[0].entity_id: mention
        for mention in mentions
        if mention.status == "resolved"
    }


def resolve_followup(
    question: str,
    names: dict[tuple[str, ...], tuple[Identity, ...]],
    history: Sequence[StoredMessage],
    requested: str | None = None,
) -> Followup:
    query = normalize(question)
    scope = continuity(query, requested)
    current = resolve(query, names)
    context = question_for_generation(query)
    without_scope = _without_scope(context)
    scope_only = (
        scope.status != "unspecified"
        and set(WORDS.findall(without_scope.casefold())) <= SCOPE_WORDS
    )
    switch = TOPIC_SWITCH.match(without_scope)
    topic_only = bool(
        switch
        and len(current) == 1
        and WORDS.findall(without_scope[switch.end() :].casefold())
        == WORDS.findall(current[0].name.casefold())
    )
    pronoun = PRONOUN.search(context)
    earlier_pronoun = bool(
        pronoun
        and (not current or current[0].name.casefold() not in context[: pronoun.start()].casefold())
    )
    uses_history = (
        scope_only
        or topic_only
        or earlier_pronoun
        or (not current and bool(ELLIPTICAL.match(context)))
    )
    if not uses_history:
        return Followup(question, query, scope.explicit_filter)

    previous = next((message for message in reversed(history) if message.role == "user"), None)
    if previous is None or previous.effective_query is None:
        if (
            current
            and not scope_only
            and not topic_only
            and len(_topics(current)) == 1
            and all(mention.status == "resolved" for mention in current)
        ):
            return Followup(question, query, scope.explicit_filter)
        return Followup(
            question, None, None, clarification="Which character or earlier question do you mean?"
        )

    earlier = resolve(previous.effective_query, names)
    topics = _topics(earlier)
    source = previous.id
    if scope_only:
        if not topics or any(mention.status != "resolved" for mention in earlier):
            return Followup(question, None, None, source, "Which character do you mean?")
        if scope.status == "multiple" and not scope.explicit_filter:
            return Followup(
                question, None, None, source, "Which continuity should the follow-up use?"
            )
        effective = _without_scope(question_for_generation(previous.effective_query))
    elif topic_only:
        if (
            len(topics) != 1
            or current[0].status != "resolved"
            or any(mention.status != "resolved" for mention in earlier)
        ):
            return Followup(
                question, None, None, source, "Which character does the follow-up refer to?"
            )
        previous_question = _without_scope(question_for_generation(previous.effective_query))
        aliases = sorted({mention.name for mention in earlier}, key=lambda name: (-len(name), name))
        pattern = rf"(?<!\w)(?:{'|'.join(map(re.escape, aliases))})(?!\w)"
        effective, replacements = re.subn(
            pattern,
            lambda _: current[0].name,
            previous_question,
            flags=re.IGNORECASE,
        )
        if not replacements:
            return Followup(
                question, None, None, source, "Please restate the full follow-up question."
            )
    else:
        if len(topics) != 1 or any(
            mention.status != "resolved" for mention in (*earlier, *current)
        ):
            return Followup(
                question, None, None, source, "Which character does the follow-up refer to?"
            )
        if current and len(PRONOUN.findall(context)) > 1:
            return Followup(
                question, None, None, source, "Which character does each pronoun refer to?"
            )
        referent = next(iter(topics.values())).name
        effective = f"{context} Earlier referent: {referent}."

    if scope.status == "unspecified":
        scope = continuity(previous.effective_query, previous.continuity)
        if scope.status == "multiple" and not scope.explicit_filter:
            return Followup(
                question, None, None, source, "Which continuity should the follow-up use?"
            )
    selected = scope.explicit_filter
    if selected is None and scope.status != "multiple":
        requested_scopes = scope.universes or scope.media
        if len(requested_scopes) == 1:
            selected = requested_scopes[0]
    try:
        effective = normalize(effective)
    except ValueError:
        return Followup(
            question, None, None, source, "Please restate the follow-up in a shorter question."
        )
    return Followup(question, effective, selected, source)


def ask_turn(
    store: ConversationStore,
    conversation_id: str,
    question: str,
    names: dict[tuple[str, ...], tuple[Identity, ...]],
    answer: Callable[[str, str | None], RagResult],
    *,
    budget: HistoryBudget = DEFAULT_HISTORY,
    requested: str | None = None,
    check_active: Callable[[], object] | None = None,
) -> ChatTurn:
    snapshot, previous = store.history(conversation_id, budget)
    resolution = resolve_followup(question, names, previous, requested)
    rag = None
    if resolution.query is None:
        status = "clarification_needed"
        text = resolution.clarification or "Please clarify the question."
        response = AssistantResponse.needs_clarification(text)
    else:
        rag = answer(resolution.query, resolution.continuity)
        status = rag.status
        text = rag.error.message if rag.error else rag.answer
        response = AssistantResponse.from_rag(rag) if status != "technical_failure" else None
    user, assistant = store.append_turn(
        snapshot,
        question=question,
        effective_query=resolution.query,
        continuity=resolution.continuity,
        answer=text,
        status=status,
        response_json=response.model_dump_json() if response else None,
        check_active=check_active,
    )
    return ChatTurn(conversation_id, user.id, assistant.id, status, text, resolution, rag)
