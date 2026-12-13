"""Inference-independent, typed response composition for each conversation turn."""

from __future__ import annotations

from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from herbie.assistant_response import (
    AssistantResponse,
    CitationResponse,
    EditorialImage,
    FrameworkAsset,
    FrameworkBlock,
    FrameworkEvidence,
    FrameworkResponse,
    FrameworkSubject,
)
from herbie.assistant_response import FrameworkFact as FactRecord
from herbie.assistant_response import FrameworkRelationship as SourcedRelationship
from herbie.assistant_response import FrameworkStage as StageOutcome
from herbie.query_resolution import marvel_records

Outcome = Literal["not_applicable", "pending", "completed", "unavailable", "failed"]


class PlannedComponent(BaseModel):
    id: str
    kind: Literal[
        "narrative", "subject", "visual", "comparison", "relationship", "facts", "sources"
    ]
    subject_ids: tuple[str, ...] = ()
    segment_indices: tuple[int, ...] = ()
    fact_ids: tuple[str, ...] = ()
    relationship_ids: tuple[str, ...] = ()
    asset_ids: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()


class FrameworkState(BaseModel):
    """Per-turn preparation; may be built without invoking a model."""

    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    original_query: str
    primary_subjects: list[FrameworkSubject] = Field(default_factory=list)
    contextual_subjects: list[FrameworkSubject] = Field(default_factory=list)
    ambiguous_identities: list[str] = Field(default_factory=list)
    continuity: str | None = None
    structured_records: list[dict] = Field(default_factory=list)
    knowledge_evidence: list[FrameworkEvidence] = Field(default_factory=list)
    facts: list[FactRecord] = Field(default_factory=list)
    relationships: list[SourcedRelationship] = Field(default_factory=list)
    planned_components: list[PlannedComponent] = Field(default_factory=list)
    visual_subject_ids: list[str] = Field(default_factory=list)
    visual_assets: list[EditorialImage] = Field(default_factory=list)
    asset_associations: list[FrameworkAsset] = Field(default_factory=list)
    narrative: list[dict] = Field(default_factory=list)
    stage_outcomes: dict[str, StageOutcome] = Field(default_factory=dict)
    completion_outcome: Outcome = "pending"


def _source_id(source: dict, entity: str, label: str) -> str | None:
    url = source.get("url") if isinstance(source, dict) else None
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    revision = source.get("revision")
    digest = sha256(f"{entity}|{label}|{url}|{revision}".encode()).hexdigest()[:16]
    return f"registry:{digest}"


def prepare_framework(query: str, data: dict, evidence: dict | None = None) -> FrameworkState:
    """Create deterministic display facts and components from compiled context."""
    primary = [
        FrameworkSubject(**{**row, "role": "primary"}) for row in data.get("primary_entities", [])
    ]
    contextual = [
        FrameworkSubject(**{**row, "role": "contextual"})
        for row in data.get("contextual_entities", [])
    ]
    state = FrameworkState(
        original_query=query,
        primary_subjects=primary,
        contextual_subjects=contextual,
        ambiguous_identities=list(data.get("ambiguous_entities", [])),
        continuity=data.get("required_segment_continuity"),
        structured_records=data.get("registry_background", []),
        knowledge_evidence=[
            FrameworkEvidence(
                ref=ref,
                chunk_id=passage.chunk_id,
                title=passage.provenance.get("title"),
                section=passage.provenance.get("section"),
                continuity=passage.continuity,
                source_url=passage.source_url,
                revision_id=passage.revision_id,
            )
            for ref, passage in (evidence or {}).items()
        ],
        stage_outcomes={
            "knowledge": StageOutcome(
                status="completed"
                if data.get("excerpts")
                else (
                    "unavailable"
                    if data.get("retrieval_unavailable")
                    else "completed"
                    if data.get("knowledge_searches")
                    else "not_applicable"
                )
            ),
            "presentation": StageOutcome(status="completed"),
            "visual_discovery": StageOutcome(status="pending"),
            "narrative": StageOutcome(status="pending"),
            "validation": StageOutcome(status="pending"),
        },
    )
    names_by_id = {row["entity_id"]: row["name"] for row in marvel_records()}
    for item in (*primary, *contextual):
        names_by_id.setdefault(item.entity_id, item.name)
    state.visual_subject_ids = [subject.entity_id for subject in primary]
    record_by_id = {row.get("entity_id"): row for row in state.structured_records}
    for subject in primary:
        record = record_by_id.get(subject.entity_id, {})
        facts = record.get("facts", {})
        for label, detail in facts.items():
            if label == "instance_of" or not isinstance(detail, dict):
                continue
            value = detail.get("value")
            if isinstance(value, (str, int, float)):
                values = [str(value)]
            elif isinstance(value, list) and all(
                isinstance(item, (str, int, float)) for item in value
            ):
                values = [", ".join(map(str, value))]
            else:
                continue
            if values[0]:
                state.facts.append(
                    FactRecord(
                        id=f"fact:{subject.entity_id}:{label}",
                        entity_id=subject.entity_id,
                        label=label.replace("_", " "),
                        value=values[0],
                        source_id=_source_id(detail.get("source", {}), subject.entity_id, label),
                    )
                )
        for relationship in record.get("relationships", []):
            target = relationship.get("target")
            predicate = relationship.get("predicate")
            if not isinstance(target, str) or not isinstance(predicate, str):
                continue
            source_id = _source_id(relationship.get("source", {}), subject.entity_id, predicate)
            source_entity_id, target_entity_id = subject.entity_id, target
            display_predicate = predicate
            if predicate == "offspring_of":
                source_entity_id, target_entity_id = target, subject.entity_id
                display_predicate = "offspring"
            state.relationships.append(
                SourcedRelationship(
                    id=f"relationship:{subject.entity_id}:{predicate}:{target}",
                    source_entity_id=source_entity_id,
                    target_entity_id=target_entity_id,
                    predicate=display_predicate,
                    source_name=names_by_id.get(source_entity_id),
                    target_name=names_by_id.get(target_entity_id),
                    source_id=source_id,
                )
            )

    if state.primary_subjects:
        state.planned_components.append(
            PlannedComponent(
                id="subjects", kind="subject", subject_ids=tuple(item.entity_id for item in primary)
            )
        )
    if len(primary) > 1 and any(
        word in query.casefold() for word in ("compare", "difference", "differ")
    ):
        labels_by_subject = [
            {fact.label for fact in state.facts if fact.entity_id == subject.entity_id}
            for subject in primary
        ]
        common = set.intersection(*labels_by_subject) if labels_by_subject else set()
        if common:
            state.planned_components.append(
                PlannedComponent(
                    id="comparison",
                    kind="comparison",
                    subject_ids=tuple(item.entity_id for item in primary),
                    fact_ids=tuple(fact.id for fact in state.facts if fact.label in common),
                )
            )
    if state.relationships:
        state.planned_components.append(
            PlannedComponent(
                id="relationships",
                kind="relationship",
                relationship_ids=tuple(item.id for item in state.relationships),
            )
        )
    has_comparison = any(component.kind == "comparison" for component in state.planned_components)
    if state.facts and not has_comparison:
        state.planned_components.append(
            PlannedComponent(
                id="facts", kind="facts", fact_ids=tuple(item.id for item in state.facts)
            )
        )
    source_ids = tuple(
        dict.fromkeys(
            item.source_id for item in (*state.facts, *state.relationships) if item.source_id
        )
    )
    if source_ids:
        state.planned_components.append(
            PlannedComponent(id="structured-sources", kind="sources", source_ids=source_ids)
        )
    return state


def finalize_framework(
    state: FrameworkState,
    response: AssistantResponse,
    images: list[EditorialImage],
    *,
    visual_outcome: StageOutcome | None = None,
) -> FrameworkResponse:
    """Bind validated narrative and eligible visuals; sources remain trusted metadata."""
    state.narrative = [
        segment.model_dump() for segment in (response.v2.segments if response.v2 else [])
    ]
    state.visual_assets = images
    subject_ids = {item.name.casefold(): item.entity_id for item in state.primary_subjects}
    subject_ids.update({item.name.casefold(): item.entity_id for item in state.contextual_subjects})
    state.asset_associations = [
        FrameworkAsset(
            id=image.asset_id or image.url or image.source_url,
            subject_id=subject_ids.get((image.entity or "").casefold()),
            rights_status=image.rights_status,
            disposition="inline_eligible"
            if image.rights_status == "licensed"
            else "external_reference",
            source_url=image.source_url,
            license=image.license or None,
            license_url=image.license_url or None,
            source_domain=image.source_domain,
            source_label=image.source_label,
            match_score=image.match_score,
        )
        for image in images
    ]
    state.stage_outcomes["narrative"] = StageOutcome(
        status="completed" if state.narrative else "failed"
    )
    state.stage_outcomes["validation"] = StageOutcome(status="completed")
    state.stage_outcomes["visual_discovery"] = visual_outcome or StageOutcome(
        status="completed" if images else "not_applicable"
    )


    primary_ids = tuple(
        item.entity_id for item in state.primary_subjects
    )
    blocks: list[FrameworkBlock] = []

    narrative_count = len(state.narrative)

    components = [
        FrameworkBlock.model_validate(component.model_dump())
        for component in state.planned_components
        if component.kind != "subject"
    ]

    has_enrichment = bool(components or images)

    # Open naturally with generated narrative.
    if narrative_count:
        intro_count = 1 if has_enrichment else narrative_count

        blocks.append(
            FrameworkBlock(
                id="narrative-intro",
                kind="narrative",
                segment_indices=tuple(range(intro_count)),
            )
        )
    else:
        intro_count = 0

    # Keep subject-specific visual material close to the introduction.
    if images:
        blocks.append(
            FrameworkBlock(
                id="visuals",
                kind="visual",
                asset_ids=tuple(
                    image.asset_id or image.url or image.source_url
                    for image in images
                ),
                subject_ids=tuple(
                    dict.fromkeys(
                        subject.entity_id
                        for subject in state.primary_subjects
                        if any(
                            (image.entity or "").casefold()
                            == subject.name.casefold()
                            for image in images
                        )
                    )
                ),
            )
        )

    # Present meaningful structured components.
    blocks.extend(
        component
        for component in components
        if component.kind != "sources"
    )

    # Continue the explanation without duplicating the introduction.
    if narrative_count > intro_count:
        blocks.append(
            FrameworkBlock(
                id="narrative-body",
                kind="narrative",
                segment_indices=tuple(
                    range(intro_count, narrative_count)
                ),
            )
        )

    # Keep supporting references at the end.
    blocks.extend(
        component
        for component in components
        if component.kind == "sources"
    )


    if not response.v2 or not response.v2.incomplete:
        outcome: Outcome = "completed"
    elif state.narrative:
        outcome = "unavailable"
    else:
        outcome = "failed"
    state.completion_outcome = outcome

    for fact in state.facts:
        if fact.source_id and not any(c.id == fact.source_id for c in response.citations):
            row = next(
                record
                for record in state.structured_records
                if record.get("entity_id") == fact.entity_id
            )
            detail = next(
                value
                for key, value in row.get("facts", {}).items()
                if key.replace("_", " ") == fact.label
            )
            source = detail.get("source", {})
            response.citations.append(
                CitationResponse(
                    id=fact.source_id,
                    title=row.get("name"),
                    source_url=source["url"],
                    revision_id=source.get("revision"),
                    continuity=row.get("continuity", "unknown"),
                    section=source.get("section"),
                    license=source.get("license"),
                    license_url=source.get("license_url"),
                    attribution=source.get("attribution"),
                    attribution_url=source.get("attribution_url"),
                )
            )
    for relationship in state.relationships:
        if not relationship.source_id or any(
            c.id == relationship.source_id for c in response.citations
        ):
            continue
        row = next(
            record
            for record in state.structured_records
            if any(
                _source_id(
                    rel.get("source", {}), record.get("entity_id", ""), rel.get("predicate", "")
                )
                == relationship.source_id
                for rel in record.get("relationships", [])
            )
        )
        source = next(
            rel["source"]
            for rel in row.get("relationships", [])
            if _source_id(rel.get("source", {}), row.get("entity_id", ""), rel.get("predicate", ""))
            == relationship.source_id
        )
        response.citations.append(
            CitationResponse(
                id=relationship.source_id,
                title=row.get("name"),
                source_url=source["url"],
                revision_id=source.get("revision"),
                continuity=row.get("continuity", "unknown"),
                section=source.get("section"),
                license=source.get("license"),
                license_url=source.get("license_url"),
                attribution=source.get("attribution"),
                attribution_url=source.get("attribution_url"),
            )
        )
    has_sourced_records = any(item.source_id for item in (*state.facts, *state.relationships))
    if has_sourced_records and response.status == "insufficient" and not response.abstained:
        # Status describes the complete composed turn, not only model prose.
        # Mark a mixed answer when trusted structured records supply evidence
        # that the narrative retrieval path did not return.
        response.status = "partial"
        if response.v2:
            response.v2.coverage = "mixed"
    return FrameworkResponse(
        subjects=[*state.primary_subjects, *state.contextual_subjects],
        ambiguous_identities=state.ambiguous_identities,
        facts=state.facts,
        relationships=state.relationships,
        assets=state.asset_associations,
        blocks=blocks,
        stage_outcomes=state.stage_outcomes,
        completion_outcome=outcome,
    )
