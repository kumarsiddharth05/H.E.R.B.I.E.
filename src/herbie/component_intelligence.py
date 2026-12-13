
"""Inference-independent component relevance and placement."""

from __future__ import annotations

import re
from dataclasses import dataclass


STOPWORDS = frozenset("""
a an the is are was were be been being
of in on at to for from by with as and
or but that this these those it its
he she they them his her their
has have had does did do
what which who how why
""".split())



def terms(text: str) -> set[str]:
    result = set()

    for word in re.findall(r"[a-z0-9]+", text.casefold()):
        if word in STOPWORDS:
            continue

        if len(word) > 5 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 5 and word.endswith("ing"):
            word = word[:-3]
        elif len(word) > 4 and word.endswith("ed"):
            word = word[:-2]
        elif len(word) > 4 and word.endswith("s"):
            word = word[:-1]

        result.add(word)

    return result


def redundancy(content: str, narrative: list[str]) -> float:
    content_terms = terms(content)

    if not content_terms:
        return 0.0

    windows = list(narrative)

    windows.extend(
        " ".join(narrative[index:index + 2])
        for index in range(len(narrative) - 1)
    )

    windows.extend(
        " ".join(narrative[index:index + 3])
        for index in range(len(narrative) - 2)
    )

    return max(
        (
            len(content_terms & terms(window))
            / len(content_terms)
            for window in windows
        ),
        default=0.0,
    )



def relevance(first: str, second: str) -> float:
    a = terms(first)
    b = terms(second)

    if not a or not b:
        return 0.0

    return len(a & b) / len(a | b)


def redundancy(content: str, narrative: list[str]) -> float:
    content_terms = terms(content)

    if not content_terms:
        return 0.0

    return max(
        (
            len(content_terms & terms(paragraph))
            / len(content_terms)
            for paragraph in narrative
        ),
        default=0.0,
    )


@dataclass(frozen=True)
class ComponentCandidate:
    id: str
    kind: str
    content: str
    subjects: tuple[str, ...] = ()
    evidence_quality: float = 0.0
    explanatory_value: float = 0.5
    space_cost: float = 0.3


@dataclass(frozen=True)
class ComponentDecision:
    id: str
    kind: str
    score: float
    anchor: int | None
    redundancy: float
    selected: bool
    reason: str


def find_anchor(
    candidate: ComponentCandidate,
    narrative: list[str],
) -> int | None:

    best_index = None
    best_score = 0.0

    for index, paragraph in enumerate(narrative):
        text = paragraph.casefold()

        subject_matches = sum(
            bool(
                re.search(
                    rf"\b{re.escape(name.casefold())}\b",
                    text,
                )
            )
            for name in candidate.subjects
            if name.strip()
        )

        semantic_score = relevance(
            candidate.content,
            paragraph,
        )

        score = (
            subject_matches * 0.55
            + semantic_score * 0.45
        )

        if score > best_score:
            best_score = score
            best_index = index

    return best_index


def evaluate_candidate(
    candidate: ComponentCandidate,
    query: str,
    narrative: list[str],
) -> ComponentDecision:

    query_relevance = relevance(
        query,
        candidate.content,
    )

    anchor = find_anchor(candidate, narrative)

    duplicate = (
        redundancy(candidate.content, narrative)
        if candidate.kind in {"facts", "comparison"}
        else 0.0
    )

    contextual_value = (
        relevance(
            candidate.content,
            narrative[anchor],
        )
        if anchor is not None
        else 0.0
    )

    score = (
        0.25 * query_relevance
        + 0.20 * contextual_value
        + 0.25 * candidate.evidence_quality
        + 0.30 * candidate.explanatory_value
        - 0.45 * duplicate
        - 0.15 * candidate.space_cost
    )

    selected = score >= 0.20
    reason = "Component contributes useful information"

    if (
        candidate.kind in {"facts", "comparison"}
        and candidate.evidence_quality <= 0
    ):
        selected = False
        reason = "Insufficient sourced evidence"

    elif candidate.kind == "facts" and duplicate >= 0.70:
        selected = False
        reason = "Information already present in narrative"

    elif not selected:
        reason = "Insufficient contextual value"

    return ComponentDecision(
        id=candidate.id,
        kind=candidate.kind,
        score=round(score, 4),
        anchor=anchor,
        redundancy=round(duplicate, 4),
        selected=selected,
        reason=reason,
    )


def rank_candidates(
    candidates: list[ComponentCandidate],
    query: str,
    narrative: list[str],
) -> list[ComponentDecision]:

    decisions = [
        evaluate_candidate(candidate, query, narrative)
        for candidate in candidates
    ]

    return sorted(
        decisions,
        key=lambda decision: decision.score,
        reverse=True,
    )
