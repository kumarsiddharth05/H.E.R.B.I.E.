
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class CompositionPlan:
    intent: str
    visual_layout: str
    prioritize_relationships: bool = False
    prioritize_comparison: bool = False
    show_facts: bool = False


def plan_composition(
    query: str,
    subject_count: int,
) -> CompositionPlan:

    text = query.casefold()

    if subject_count >= 2 and re.search(
        r"\b(compare|comparison|versus|vs|difference|stronger|better)\b",
        text,
    ):
        return CompositionPlan(
            intent="comparison",
            visual_layout="comparison",
            prioritize_comparison=True,
        )

    if re.search(
        r"\b(hierarchy|lineage|family tree|relationship|offspring|connected)\b",
        text,
    ):
        return CompositionPlan(
            intent="relationship",
            visual_layout="gallery",
            prioritize_relationships=True,
        )

    if re.search(
        r"\b(timeline|chronology|publication history|evolution)\b",
        text,
    ):
        return CompositionPlan(
            intent="chronology",
            visual_layout="gallery",
        )

    if re.search(
        r"\b(rabbit hole|deep dive|philosophy|symbolism|themes|meaning)\b",
        text,
    ):
        return CompositionPlan(
            intent="exploration",
            visual_layout="compact",
        )

    if subject_count == 1 and re.search(
        r"\b(who is|tell me about|profile|introduce|origins?)\b",
        text,
    ):
        return CompositionPlan(
            intent="profile",
            visual_layout="portrait",
            show_facts=True,
        )

    if subject_count > 1:
        return CompositionPlan(
            intent="overview",
            visual_layout="gallery",
        )

    return CompositionPlan(
        intent="conversation",
        visual_layout="compact",
    )

@dataclass(frozen=True)
class EditorialHierarchy:
    headline: str | None
    lead: bool
    accent: str
    reading_mode: str


FACETS = {
    "philosophy": r"\b(philosophy|ideology|worldview|morality)\b",
    "origins": r"\b(origin|origins|backstory|childhood)\b",
    "evolution": r"\b(evolution|transformation|development)\b",
    "powers": r"\b(powers|abilities|strength|capabilities)\b",
    "identity": r"\b(identity|free will|destiny|purpose)\b",
    "legacy": r"\b(legacy|impact|significance)\b",
}

SUBJECT_ACCENTS = {
    "galactus": "#9674c5",
    "doctor doom": "#79966e",
    "loki": "#a99b53",
    "venom": "#a7adb7",
    "carnage": "#c34b50",
    "iron man": "#ca9452",
    "magneto": "#a66caa",
    "thor": "#829fc2",
    "spider-man": "#ce515c",
}


def editorial_hierarchy(
    query: str,
    subjects: list[str],
    narrative: list[str],
) -> EditorialHierarchy:

    names = [
        name.split(" (", 1)[0].strip()
        for name in subjects
        if name.strip()
    ]

    text = query.casefold()

    word_count = sum(
        len(paragraph.split())
        for paragraph in narrative
    )

    accent = SUBJECT_ACCENTS.get(
        names[0].casefold() if names else "",
        "#bd414b",
    )

    headline = None

    if not names or word_count < 100:
        return EditorialHierarchy(
            headline=None,
            lead=False,
            accent=accent,
            reading_mode="direct",
        )

    if len(names) >= 2:
        if re.search(
            r"\b(compare|versus|vs|difference)\b",
            text,
        ):
            headline = " vs ".join(names[:3])

    elif len(names) == 1:
        subject = names[0]

        for facet, pattern in FACETS.items():
            if re.search(pattern, text):
                headline = {
                    "philosophy": f"The philosophy of {subject}",
                    "origins": f"The origins of {subject}",
                    "evolution": f"The evolution of {subject}",
                    "powers": f"The power of {subject}",
                    "identity": f"{subject}: Identity and purpose",
                    "legacy": f"The legacy of {subject}",
                }[facet]
                break

        if headline is None and re.search(
            r"\b(tell me about|who is|explore|deep dive|rabbit hole)\b",
            text,
        ):
            headline = subject

    return EditorialHierarchy(
        headline=headline,
        lead=bool(headline and word_count >= 160),
        accent=accent,
        reading_mode=(
            "editorial" if headline else "conversation"
        ),
    )
