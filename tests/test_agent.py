import json
from contextlib import contextmanager
from dataclasses import replace

import pytest

from herbie import agent_cli, agent_runtime
from herbie.agent import AgentLimits, run_agent
from herbie.conversation import ConversationStore
from herbie.index_corpus import point_id
from herbie.llm import LLMError, ProviderResponse, Target
from herbie.query_resolution import Identity
from herbie.records import sha256
from herbie.retrieval import prepare
from herbie.vector_store import CloudError, SearchHit

THOR = Identity("thor", "Thor", "character", "mixed")
DOOM = Identity("doom", "Doctor Doom", "character", "marvel_comics")
PETER = Identity("peter", "Peter Parker", "character", "mixed")
MILES = Identity("miles", "Miles Morales", "character", "mixed")
NAMES = {
    ("thor",): (THOR,),
    ("doctor", "doom"): (DOOM,),
    ("victor", "von", "doom"): (DOOM,),
    ("spider", "man"): (PETER, MILES),
    ("peter", "parker"): (PETER,),
    ("miles", "morales"): (MILES,),
}


def hit(entity, chunk, text, *, revision=4, scope="mixed"):
    url = f"https://example.test/wiki/{entity.entity_id}"
    return SearchHit(
        point_id(chunk),
        0.8,
        {
            "chunk_id": chunk,
            "content_hash": sha256(text),
            "document_id": entity.entity_id,
            "source_url": url,
            "revision_id": revision,
            "entity_id": entity.entity_id,
            "continuity": scope,
            "provenance": {
                "document_id": entity.entity_id,
                "source_url": url,
                "revision_id": revision,
                "title": entity.title,
            },
        },
        text,
    )


class Reader:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def search(self, query, **kwargs):
        self.calls.append((query, kwargs))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


class Drafts:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.prompts = []

    def generate(self, model, request):
        assert request.mode == "native" and request.schema is not None
        data = json.loads(request.messages[-1].content)
        self.prompts.append(data)
        response = next(self.responses, None)
        if isinstance(response, Exception):
            raise response
        if response is None:
            response = json.dumps(
                {
                    "status": "supported",
                    "unanswered": [],
                    "claims": [
                        {"kind": "fact", "text": item["text"], "refs": [item["id"]]}
                        for item in data["evidence"]
                    ],
                }
            )
        return ProviderResponse(response, model)


def targets(adapter):
    return (Target("mock", "mock", adapter),)


def test_focused_search_uses_the_same_continuity_and_preserves_claim_provenance():
    question = "What artifacts do Thor and Victor von Doom use in Marvel Comics?"
    query = prepare(NAMES, question)
    hammer = hit(THOR, "hammer", "Thor carries Mjolnir.")
    mask = hit(DOOM, "mask", "Doctor Doom wears a metal mask.")
    reader = Reader([hammer], [hammer, mask])
    model = Drafts()
    result = run_agent(query, reader, targets(model), prior_retrieval_requests=1)
    assert len(reader.calls) == 2 and len(model.prompts) == 1
    assert all(call[1]["filter_expression"] == query.metadata_filter for call in reader.calls)
    assert result.searches[1].focus_entity_id == DOOM.entity_id
    assert result.searches[1].query.endswith("Focus character or topic: Doctor Doom.")
    assert model.prompts[0]["question"] == question
    assert result.rag.retrieval.original_query == question and query.passages == []
    assert result.rag.retrieval_requests == 3 and result.rag.generation_requests == 1
    assert result.rag.status == "supported"
    assert {p.chunk_id: p.revision_id for p in result.rag.citations.values()} == {
        "hammer": 4,
        "mask": 4,
    }


def test_search_budget_and_coverage_stop_speculative_searches():
    query = prepare(NAMES, "What do Thor and Doctor Doom carry?")
    hammer = hit(THOR, "hammer", "Thor carries Mjolnir.")
    mask = hit(DOOM, "mask", "Doctor Doom wears a mask.")
    enough = Reader([hammer, mask])
    bounded = Reader([hammer])
    assert len(run_agent(query, enough, targets(Drafts())).searches) == 1
    assert (
        len(run_agent(query, bounded, targets(Drafts()), limits=AgentLimits(searches=1)).searches)
        == 1
    )


def test_search_limit_applies_to_uncovered_multiple_subjects():
    query = prepare(NAMES, "How do Thor, Doctor Doom, Peter Parker and Miles Morales compare?")
    reader = Reader([], [], [])
    model = Drafts()
    result = run_agent(query, reader, targets(model))
    assert [step.focus_entity_id for step in result.searches] == [None, "thor", "doom"]
    assert result.rag.status == "insufficient"
    assert not model.prompts and result.rag.total_requests == 3


@pytest.mark.parametrize("question", ["Who is Spider-Man?", "Who is Ultimate Spider-Man?"])
def test_unresolved_alias_is_never_guessed_by_the_planner(question):
    reader = Reader()
    result = run_agent(prepare(NAMES, question), reader, ())
    assert not result.searches and not reader.calls
    assert result.rag.retrieval.mentions and not result.rag.retrieval.resolved_entities
    assert result.rag.status == "ambiguous" and result.search_stop == "clarification"


@pytest.mark.parametrize("initial", [True, False])
def test_corpus_failure_without_evidence_is_technical(initial):
    error = CloudError("Corpus provider timed out")
    reader = Reader(error) if initial else Reader([], error)
    model = Drafts()
    result = run_agent(prepare(NAMES, "Who is Thor?"), reader, targets(model))
    assert result.rag.status == "technical_failure"
    assert result.rag.error.code == "retrieval_failure" and not model.prompts
    assert result.searches[-1].status == "technical_failure"


def test_failed_supplement_keeps_original_evidence_and_records_failure():
    hammer = hit(THOR, "hammer", "Thor carries Mjolnir.")
    reader = Reader([hammer], CloudError("Supplement failed"))
    result = run_agent(prepare(NAMES, "Thor and Doctor Doom?"), reader, targets(Drafts()))
    assert result.searches[-1].error == "Supplement failed"
    assert result.rag.status == "supported" and result.rag.retrieval.warnings
    assert [p.chunk_id for p in result.rag.citations.values()] == ["hammer"]


def test_malformed_corpus_record_fails_before_generation():
    valid = hit(THOR, "hammer", "Thor carries Mjolnir.")
    reader = Reader([replace(valid, text="Text inconsistent with the stored hash.")])
    model = Drafts()
    result = run_agent(prepare(NAMES, "Who is Thor?"), reader, targets(model))
    assert result.rag.status == "technical_failure" and not result.rag.citations
    assert len(reader.calls) == 1 and not model.prompts


def test_generation_budget_applies_to_fallback_and_repair():
    query = prepare(NAMES, "Who is Thor?")
    hammer = hit(THOR, "hammer", "Thor carries Mjolnir.")
    unavailable = Drafts(LLMError("unavailable", "First provider unavailable"))
    alternate = Drafts()
    result = run_agent(
        query,
        Reader([hammer]),
        [Target("first", "mock", unavailable), Target("alt", "mock", alternate)],
        limits=AgentLimits(generation_requests=1),
    )
    assert result.rag.error.code == "unavailable" and not alternate.prompts
    bad = Drafts('{"invalid": true}')
    stopped = run_agent(
        query, Reader([hammer]), targets(bad), limits=AgentLimits(generation_requests=1)
    )
    assert stopped.rag.error.code == "agent_generation_budget"
    assert stopped.rag.generation_requests == 1 and stopped.rag.citations == {}
    repaired = run_agent(query, Reader([hammer]), targets(Drafts('{"invalid": true}')))
    assert repaired.rag.status == "supported" and repaired.rag.generation_requests == 2


def test_model_supplied_action_or_unknown_citation_cannot_trigger_a_tool_call():
    hammer = hit(THOR, "hammer", "Thor carries Mjolnir.")
    reader = Reader([hammer])
    draft = {
        "status": "supported",
        "unanswered": [],
        "claims": [{"kind": "fact", "text": hammer.text, "refs": ["forged"]}],
        "tool": {"action": "fetch", "url": "https://example.test"},
    }
    model = Drafts(json.dumps(draft))
    result = run_agent(
        prepare(NAMES, "Who is Thor?"),
        reader,
        targets(model),
        limits=AgentLimits(generation_requests=1),
    )
    assert len(reader.calls) == 1 and len(model.prompts) == 1
    assert result.rag.status == "technical_failure" and not result.rag.answer


def test_multi_part_search_uses_evidence_gaps_then_refines_terms():
    original = "Who created Thor, and what hammer does he carry?"
    hammer = hit(THOR, "hammer", "Thor's hammer is Mjolnir.")
    creator = hit(THOR, "creator", "Thor was created by writer A.", revision=8)
    reader = Reader([hammer], [hammer], [creator])
    model = Drafts()
    output = run_agent(prepare(NAMES, original), reader, targets(model), names=NAMES)
    assert [step.round for step in output.searches] == [0, 1, 2]
    assert [step.reason for step in output.searches] == [
        "initial",
        "uncovered_part",
        "keyword_refinement",
    ]
    assert output.searches[1].query == "Who created Thor"
    assert output.searches[2].query == "Thor created"
    assert [part.subjects for part in output.parts] == [(THOR,), (THOR,)]
    assert model.prompts[0]["question"] == original
    assert {source.chunk_id: source.revision_id for source in output.sources} == {
        "hammer": 4,
        "creator": 8,
    }
    assert next(
        source for source in output.sources if source.chunk_id == "creator"
    ).content_hash == sha256(creator.text)
    assert len(output.rag.citations) == 2 and output.rag.status == "supported"


def test_refinement_uses_part_scope_and_rejects_cross_scope_passages():
    question = "Who plays Thor in the MCU, and what mask does Doctor Doom wear in Marvel Comics?"
    actor = hit(THOR, "actor", "Actor A plays Thor in the MCU.", scope="mcu")
    impostor = hit(DOOM, "impostor", "Doctor Doom wears a copper mask.", scope="mcu")
    mask = hit(DOOM, "mask", "Doctor Doom wears a metal mask.", scope="marvel_comics")
    reader = Reader([actor], [impostor, mask])
    output = run_agent(prepare(NAMES, question), reader, targets(Drafts()), names=NAMES)
    assert [call[1]["filter_expression"] for call in reader.calls] == [
        "",
        "(continuity = 'marvel_comics' OR continuity = 'mixed')",
    ]
    assert {p.chunk_id for p in output.rag.citations.values()} == {"actor", "mask"}
    assert output.rag.retrieval.continuity.media == ("mcu", "marvel_comics")
    assert any("outside the requested continuity" in w for w in output.rag.retrieval.warnings)


def test_relevance_retains_distinct_parts_when_passage_budget_is_small():
    question = "What hammer does Thor carry, and who created Doctor Doom?"
    unrelated = hit(THOR, "family", "Thor is the son of Odin.")
    hammer = hit(THOR, "hammer", "Thor's hammer is Mjolnir.")
    creator = hit(DOOM, "creator", "Doctor Doom was created by two collaborators.")
    reader = Reader([unrelated, hammer], [creator])
    output = run_agent(
        prepare(NAMES, question),
        reader,
        targets(Drafts()),
        names=NAMES,
        limits=AgentLimits(passages=2),
    )
    assert [source.chunk_id for source in output.sources] == ["hammer", "creator"]


def test_repeated_chunk_with_changed_evidence_keeps_the_first_validated_version():
    question = "What do Thor and Doctor Doom carry?"
    first = hit(THOR, "hammer", "Thor carries Mjolnir.", revision=4)
    revised = hit(THOR, "hammer", "Thor carries a staff.", revision=9)
    mask = hit(DOOM, "mask", "Doctor Doom wears a mask.")
    output = run_agent(
        prepare(NAMES, question), Reader([first], [revised, mask]), targets(Drafts())
    )
    evidence = {p.chunk_id: p for p in output.rag.citations.values()}
    assert evidence["hammer"].revision_id == 4 and "staff" not in evidence["hammer"].content
    assert any("first validated record" in warning for warning in output.rag.retrieval.warnings)


def test_duplicate_refinements_stop_in_budget_without_inference():
    query = prepare(NAMES, "Who created Thor? Who created Thor?")
    reader = Reader([], [], [])
    model = Drafts()
    output = run_agent(query, reader, targets(model), names=NAMES)
    assert len(output.searches) == len({call[0] for call in reader.calls}) == 3
    assert output.rag.status == "insufficient" and not model.prompts


def test_explicit_continuity_conflict_asks_clarification():
    query = prepare(NAMES, "What mask does Doctor Doom wear in Marvel Comics?", requested="mcu")
    reader = Reader()
    output = run_agent(query, reader, (), names=NAMES)
    assert output.search_stop == "clarification" and "continuity" in output.rag.answer
    assert not reader.calls


def test_cli_cannot_activate_an_unqualified_automatic_fallback(monkeypatch, capsys):
    primary = Target("groq", "openai/gpt-oss-120b", Drafts())
    alternative = Target("nvidia", "unqualified", Drafts())
    monkeypatch.setattr(agent_cli, "registry", lambda _: ("corpus", NAMES))
    monkeypatch.setattr(
        agent_runtime, "rag_targets", lambda *_args, **_kwargs: (primary, alternative)
    )

    def cloud_answer(query, owner, selected, limits, settings, names):
        assert selected == (primary,)
        reader = Reader([hit(THOR, "hammer", "Thor carries Mjolnir.")])
        return run_agent(query, reader, selected, limits=limits, settings=settings, names=names)

    monkeypatch.setattr(agent_cli, "_cloud_answer", cloud_answer)
    assert agent_cli.main(["Who is Thor?", "--fallback", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rag"]["provider"] == "groq"


def test_agent_cli_can_continue_conversation_with_fresh_evidence(monkeypatch, tmp_path, capsys):
    memory = tmp_path / "conversation.sqlite"
    store = ConversationStore(memory)
    conversation = store.create()
    store.append_turn(
        conversation,
        question="Who is Thor?",
        effective_query="Who is Thor?",
        continuity=None,
        answer="Previous assistant answer with INVENTED DETAILS.",
        status="supported",
    )
    reader = Reader([hit(THOR, "hammer", "Thor carries Mjolnir.")])
    model = Drafts()

    class MockIndex:
        def __init__(self, client, retries):
            assert retries == 0
            self.request_count = 0

        def ensure_collection(self, owner, *, create):
            assert owner == "owned-corpus" and not create
            self.request_count += 1

        def search(self, query, **kwargs):
            return reader.search(query, **kwargs)

    @contextmanager
    def connect(timeout):
        yield object()

    monkeypatch.setattr(agent_cli, "registry", lambda _: ("owned-corpus", NAMES))
    monkeypatch.setattr(agent_runtime, "connect", connect)
    monkeypatch.setattr(agent_runtime, "UpstashIndex", MockIndex)
    monkeypatch.setattr(agent_runtime, "rag_targets", lambda *_args, **_kwargs: targets(model))
    assert (
        agent_cli.main(
            [
                "What does he carry?",
                "--conversation-id",
                conversation.id,
                "--memory-db",
                str(memory),
                "--json",
            ]
        )
        == 0
    )
    output = json.loads(capsys.readouterr().out)
    assert output["turn"]["status"] == "supported"
    assert output["turn"]["rag"]["retrieval_requests"] == 2
    assert output["turn"]["resolution"]["query"].endswith("Earlier referent: Thor.")
    assert "INVENTED DETAILS" not in json.dumps(model.prompts)
    assert store.read(conversation.id)[0].revision == 2
