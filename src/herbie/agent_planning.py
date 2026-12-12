"""Deterministic question decomposition and evidence relevance heuristics."""

import re
from dataclasses import dataclass

from herbie.agent_tools import Registry, resolve_continuity, resolve_entities
from herbie.query_resolution import MEDIUM, WORDS, Continuity, Identity, Mention
from herbie.rag import question_for_generation
from herbie.retrieval import Passage, RetrievalResult, is_duplicate

PART_SEPARATOR = re.compile(
    r";\s*|(?<=\?)\s+(?!\s*Earlier referent:)|(?:,?\s+)(?:and|then|also)\s+"
    r"(?=(?:who|what|where|when|why|which|how|did|does|was|is|are|name|list|compare|explain|describe|give)\b)",
    re.IGNORECASE,
)
ANAPHOR = re.compile(
    r"\b(?:he|she|they|him|her|them|his|hers|their|theirs|it|its)\b", re.IGNORECASE
)
STOP_WORDS = frozenset(
    "a an and about are as at be by can character compare did do does for from give had has have "
    "he her him his how in is it its list me name of on or she tell than that the them their "
    "they this to was were what when where which who why with would you mcu marvel comics "
    "earlier referent".split()
)
MAX_PARTS = 6


@dataclass(frozen=True)
class QuestionPart:
    number: int
    text: str
    mentions: tuple[Mention, ...]
    subjects: tuple[Identity, ...]
    continuity: Continuity
    keywords: tuple[str, ...]


def scope_medium(scope: Continuity) -> str | None:
    if scope.explicit_filter in MEDIUM:
        return scope.explicit_filter
    if not scope.explicit_filter and len(scope.media) == 1 and not scope.universes:
        return scope.media[0]
    return None


def question_parts(query: RetrievalResult, names: Registry) -> tuple[QuestionPart, ...]:
    text = question_for_generation(query.normalized_query)
    # The last item remains a verbatim remainder when the planner reaches its part limit.
    pieces = [p.strip() for p in PART_SEPARATOR.split(text, maxsplit=MAX_PARTS - 1) if p.strip()]
    parts: list[QuestionPart] = []
    for number, piece in enumerate(pieces, start=1):
        mentions = resolve_entities(piece, names)
        subjects = tuple(
            {
                m.candidates[0].entity_id: m.candidates[0]
                for m in mentions
                if m.status == "resolved"
            }.values()
        )
        if not mentions and ANAPHOR.search(piece) and parts and len(parts[-1].subjects) == 1:
            subjects = parts[-1].subjects
        scope = resolve_continuity(piece, query.continuity.explicit_filter)
        if scope.status == "unspecified" and query.metadata_filter:
            scope = query.continuity
        name_words = {
            word.casefold()
            for name in (*[m.name for m in mentions], *[e.title for e in subjects])
            for word in WORDS.findall(name)
        }
        keywords = tuple(
            dict.fromkeys(
                word
                for word in WORDS.findall(piece.casefold())
                if len(word) > 1 and word not in STOP_WORDS and word not in name_words
            )
        )
        parts.append(QuestionPart(number, piece, mentions, subjects, scope, keywords))
    return tuple(parts)


def relevance(part: QuestionPart, passage: Passage) -> tuple[int, int]:
    medium = scope_medium(part.continuity)
    if medium and passage.continuity not in (medium, "mixed"):
        return (0, 0)
    universe = part.continuity.explicit_filter
    if (
        universe
        and universe.startswith("Earth-")
        and universe not in resolve_continuity(passage.content).universes
    ):
        return (0, 0)
    words = set(WORDS.findall(passage.content.casefold()))
    return (
        int(any(subject.entity_id == passage.entity_id for subject in part.subjects)),
        len(words.intersection(part.keywords)),
    )


def covers(part: QuestionPart, passage: Passage) -> bool:
    owned, overlap = relevance(part, passage)
    if part.subjects and not owned:
        return False
    return bool(overlap or (owned and not part.keywords))


def select_passages(
    parts: tuple[QuestionPart, ...], pool: list[Passage], limit: int
) -> list[Passage]:
    selected: list[Passage] = []
    seen: set[str] = set()
    # Reserve slots for covered aspects before filling by the best relevance and retrieval order.
    priorities = [
        max((p for p in pool if covers(part, p)), key=lambda p: relevance(part, p), default=None)
        for part in parts
    ]
    ranked = sorted(
        pool,
        key=lambda p: max((relevance(part, p) for part in parts), default=(0, 0)),
        reverse=True,
    )
    for passage in (*priorities, *ranked):
        if passage is None or passage.chunk_id in seen:
            continue
        seen.add(passage.chunk_id)
        if not is_duplicate(passage, selected):
            selected.append(passage)
        if len(selected) == limit:
            break
    return selected
