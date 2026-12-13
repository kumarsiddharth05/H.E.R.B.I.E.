from herbie.assistant_response import AssistantResponse, Segment, V2Details
from herbie.response_framework import finalize_framework, prepare_framework


def test_framework_prepares_from_context_without_model_instructions():
    data = {
        "required_segment_continuity": "marvel_comics",
        "primary_entities": [
            {"entity_id": "marvel:comics:venom", "name": "Venom", "continuity": "marvel_comics"},
            {
                "entity_id": "marvel:comics:carnage",
                "name": "Carnage",
                "continuity": "marvel_comics",
            },
            {"entity_id": "marvel:comics:toxin", "name": "Toxin", "continuity": "marvel_comics"},
        ],
        "contextual_entities": [],
        "ambiguous_entities": [],
        "registry_background": [
            row
            for row in __import__(
                "herbie.query_resolution", fromlist=["marvel_records"]
            ).marvel_records()
            if row["entity_id"]
            in {"marvel:comics:venom", "marvel:comics:carnage", "marvel:comics:toxin"}
        ],
    }
    state = prepare_framework("Compare Venom, Carnage and Toxin", data)
    edges = [(item.source_name, item.predicate, item.target_name) for item in state.relationships]
    assert ("Venom", "offspring", "Carnage") in edges
    assert ("Carnage", "offspring", "Toxin") in edges
    assert state.planned_components[0].kind == "subject"
    assert state.structured_records


def test_framework_finalization_keeps_source_provenance_and_narrative_independent():
    from herbie.query_resolution import marvel_records

    rows = [
        row
        for row in marvel_records()
        if row["entity_id"] in {"marvel:comics:carnage", "marvel:comics:toxin"}
    ]
    data = {
        "required_segment_continuity": None,
        "primary_entities": [
            {"entity_id": row["entity_id"], "name": row["name"], "continuity": row["continuity"]}
            for row in rows
        ],
        "contextual_entities": [],
        "ambiguous_entities": [],
        "registry_background": rows,
    }
    first = prepare_framework("Compare Carnage and Toxin", data)
    second = prepare_framework("Compare Carnage and Toxin", data)
    first_response = AssistantResponse(
        status="supported",
        abstained=False,
        v2=V2Details(
            segments=[
                Segment(
                    text="They are successive symbiotes.", basis="general", refs=(), continuity=None
                )
            ],
            gaps=[],
            followups=[],
            focus=None,
            coverage="unverified",
            provider="fixture",
            model="model",
            intent="search",
            searches=[],
            inference_calls=1,
            total_tokens=23,
            retrieval_unavailable=False,
        ),
    )
    first_final = finalize_framework(first, first_response, [])
    second_final = finalize_framework(
        second,
        first_response.model_copy(
            update={
                "v2": first_response.v2.model_copy(
                    update={
                        "segments": [
                            Segment(
                                text="That lineage has a dark history.",
                                basis="general",
                                refs=(),
                                continuity=None,
                            )
                        ]
                    }
                )
            }
        ),
        [],
    )
    assert [(item.source_name, item.target_name) for item in first_final.relationships] == [
        (item.source_name, item.target_name) for item in second_final.relationships
    ]
    assert first_final.relationships and all(item.source_id for item in first_final.relationships)
    assert {item.source_id for item in first_final.relationships} <= {
        citation.id for citation in first_response.citations
    }
    assert first_final.blocks[0].kind == "narrative"
    assert any(block.kind == "relationship" for block in first_final.blocks)
