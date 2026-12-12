import json
import sqlite3
from contextlib import closing
from uuid import UUID

import pytest

from herbie import chat_cli
from herbie.chat import ask_turn
from herbie.conversation import ConversationError, ConversationStore, HistoryBudget
from herbie.llm import ProviderResponse, Target, generate
from herbie.query_resolution import Identity
from herbie.rag import ground
from herbie.retrieval import Passage, prepare

THOR = Identity("thor", "Thor (Marvel Comics)", "character", "lead")
IRON_MAN = Identity("iron-man", "Iron Man", "character", "lead")
PETER = Identity("peter", "Peter Parker", "character", "lead")
MILES = Identity("miles", "Miles Morales", "character", "lead")
NAMES = {
    ("thor",): (THOR,),
    ("tony", "stark"): (IRON_MAN,),
    ("iron", "man"): (IRON_MAN,),
    ("peter", "parker"): (PETER,),
    ("spider", "man"): (PETER, MILES),
}


class QuoteEvidence:
    """Capture the real generation request and provide a native draft without network I/O."""

    def __init__(self):
        self.requests = []

    def generate(self, model, request):
        self.requests.append(request)
        assert request.mode == "native"
        data = json.loads(request.messages[-1].content)
        (passage,) = data["evidence"]
        return ProviderResponse(
            json.dumps(
                {
                    "status": "supported",
                    "unanswered": [],
                    "claims": [{"kind": "fact", "text": passage["text"], "refs": [passage["id"]]}],
                }
            ),
            model,
        )


def grounded(text, adapter=None):
    adapter = adapter if adapter is not None else QuoteEvidence()

    def answer(query, scope):
        retrieval = prepare(NAMES, query, requested=scope)
        retrieval.status = "ok"
        retrieval.passages = [
            Passage(
                chunk_id="fresh-chunk",
                entity_id="fixture",
                content=text,
                score=0.9,
                provider_rank=1,
                rank=1,
                continuity="mcu",
                source_url="https://example.org/source",
                revision_id=1,
                provenance={"document_id": "fresh-source", "title": "Fixture"},
            )
        ]
        return ground(
            retrieval, lambda request: generate(request, [Target("mock", "mock", adapter)])
        )

    return answer


@pytest.fixture
def conversations(tmp_path):
    return ConversationStore(tmp_path / "conversations.sqlite")


def test_continuation_resolves_user_alias_and_keeps_assistant_text_out_of_evidence(conversations):
    session = conversations.create()
    previous = conversations.append_turn(
        session,
        question="Tell me about Tony Stark in Marvel Comics.",
        effective_query="Tell me about Tony Stark in Marvel Comics.",
        continuity=None,
        answer="Earlier assistant answer only. Thor receives the INVENTED PLANET.",
        status="supported",
    )
    mock = QuoteEvidence()
    turn = ask_turn(
        conversations,
        session.id,
        "What was his first appearance?",
        NAMES,
        grounded("Iron Man first appeared in Tales of Suspense.", mock),
    )
    assert turn.status == "supported"
    assert turn.resolution.based_on == previous[0].id
    assert turn.rag.retrieval.resolved_entities == (IRON_MAN,)
    assert turn.rag.retrieval.continuity.explicit_filter == "marvel_comics"
    (request,) = mock.requests
    assert [message.role for message in request.messages] == ["system", "user"]
    assert all("INVENTED PLANET" not in message.content for message in request.messages)
    assert {passage.content for passage in turn.rag.citations.values()} == {
        "Iron Man first appeared in Tales of Suspense."
    }
    current, messages = ConversationStore(conversations.path).read(session.id)
    assert current.revision == 2
    assert [message.role for message in messages] == ["user", "assistant"] * 2
    assert [message.id for message in messages[-2:]] == [
        turn.user_message_id,
        turn.assistant_message_id,
    ]
    identifiers = {UUID(session.id), *(UUID(message.id) for message in messages)}
    assert len(identifiers) == 5


def test_scope_switch_and_follow_up_do_not_retain_previous_continuity(conversations):
    session = conversations.create()
    answer = grounded("Fixture fact.")
    ask_turn(conversations, session.id, "What is known about Thor in the MCU?", NAMES, answer)
    comics = ask_turn(conversations, session.id, "What about in Marvel Comics?", NAMES, answer)
    assert comics.resolution.query == "What is known about Thor?"
    assert comics.rag.retrieval.continuity.media == ()
    assert comics.rag.retrieval.continuity.explicit_filter == "marvel_comics"
    universe = ask_turn(conversations, session.id, "And on Earth-616?", NAMES, answer)
    assert universe.rag.retrieval.continuity.explicit_filter == "Earth-616"
    inherited = ask_turn(conversations, session.id, "Who is his father?", NAMES, answer)
    assert inherited.rag.retrieval.continuity.explicit_filter == "Earth-616"
    assert inherited.rag.retrieval.resolved_entities == (THOR,)
    switched = ask_turn(conversations, session.id, "Who is Tony Stark?", NAMES, answer)
    assert switched.resolution.based_on is None
    assert switched.rag.retrieval.continuity.status == "unspecified"


def test_assistant_only_subject_does_not_become_a_reference_anchor(conversations):
    session = conversations.create()
    ask_turn(conversations, session.id, "Name someone.", NAMES, grounded("Thor appears here."))
    turn = ask_turn(
        conversations,
        session.id,
        "Who is his father?",
        NAMES,
        lambda *_: pytest.fail("an assistant-only name must not anchor a follow-up"),
    )
    assert turn.status == "clarification_needed" and turn.rag is None


def test_topic_switch_reuses_question_with_new_alias_and_scope(conversations):
    session = conversations.create()
    answer = grounded("Fixture fact.")
    ask_turn(conversations, session.id, "What is Thor's alias in Marvel Comics?", NAMES, answer)
    turn = ask_turn(conversations, session.id, "And Tony Stark in the MCU?", NAMES, answer)
    assert turn.resolution.query == "What is Tony Stark's alias?"
    assert turn.rag.retrieval.resolved_entities == (IRON_MAN,)
    assert turn.rag.retrieval.continuity.explicit_filter == "mcu"


@pytest.mark.parametrize("earlier", ["Tell me about Thor and Tony Stark.", "Who is Spider-Man?"])
def test_ambiguous_antecedents_require_clarification_and_skip_generation(conversations, earlier):
    session = conversations.create()
    ask_turn(conversations, session.id, earlier, NAMES, grounded("Fixture fact."))
    turn = ask_turn(
        conversations,
        session.id,
        "Where was he born?",
        NAMES,
        lambda *_: pytest.fail("unclear referent must skip retrieval and inference"),
    )
    assert turn.status == "clarification_needed"
    assert turn.rag is None and turn.resolution.query is None
    current, messages = conversations.read(session.id)
    assert current.revision == 2 and messages[-1].status == "clarification_needed"


def test_mixed_prior_continuity_requires_clarification(conversations):
    session = conversations.create()
    ask_turn(
        conversations,
        session.id,
        "Tell me about Thor in Marvel Comics and the MCU.",
        NAMES,
        grounded("Fixture fact."),
    )
    turn = ask_turn(
        conversations,
        session.id,
        "Who is his father?",
        NAMES,
        lambda *_: pytest.fail("mixed referent must skip inference"),
    )
    assert turn.status == "clarification_needed" and "continuity" in turn.answer


@pytest.mark.parametrize("budget", [HistoryBudget(0, 4096), HistoryBudget(8, 3)])
def test_history_is_bounded_and_missing_antecedent_needs_clarification(conversations, budget):
    session = conversations.create()
    ask_turn(conversations, session.id, "Who is Thor?", NAMES, grounded("Fixture fact."))
    turn = ask_turn(
        conversations,
        session.id,
        "What is his alias?",
        NAMES,
        lambda *_: pytest.fail("out-of-budget subject must not be used"),
        budget=budget,
    )
    assert turn.status == "clarification_needed"
    assert turn.resolution.based_on is None


def test_history_budget_does_not_skip_newer_topics_to_use_an_older_anchor(conversations):
    session = conversations.create()
    answer = grounded("Fixture fact.")
    ask_turn(conversations, session.id, "Who is Thor?", NAMES, answer)
    ask_turn(
        conversations, session.id, "Who is Tony Stark and " + "more detail " * 8, NAMES, answer
    )
    _, history = conversations.history(session.id, HistoryBudget(8, 48))
    assert history == ()
    _, history = conversations.history(session.id, HistoryBudget(1, 4096))
    assert len(history) == 1 and history[0].role == "user" and "Tony Stark" in history[0].text


def test_isolation_and_delete_cascade(conversations):
    first, second = conversations.create(), conversations.create()
    ask_turn(conversations, first.id, "Who is Thor?", NAMES, grounded("Fixture fact."))
    isolated = ask_turn(
        conversations,
        second.id,
        "Who is his father?",
        NAMES,
        lambda *_: pytest.fail("one conversation read another conversation's history"),
    )
    assert isolated.status == "clarification_needed"
    conversations.delete(first.id)
    with pytest.raises(ConversationError, match="not found"):
        conversations.read(first.id)
    _, messages = conversations.read(second.id)
    assert len(messages) == 2 and all(message.conversation_id == second.id for message in messages)
    with closing(sqlite3.connect(conversations.path)) as db:
        assert db.execute(
            "SELECT count(*) FROM messages WHERE conversation_id = ?", (first.id,)
        ).fetchone() == (0,)


def test_turn_write_rolls_back_on_failed_assistant_insert(conversations):
    session = conversations.create()
    with closing(sqlite3.connect(conversations.path)) as db, db:
        db.execute("""CREATE TRIGGER reject_assistant BEFORE INSERT ON messages
            WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="test failure"):
        ask_turn(conversations, session.id, "Who is Thor?", NAMES, grounded("Fixture fact."))
    same, messages = conversations.read(session.id)
    assert same == session and messages == []


def test_stale_turn_rejected_after_another_writer_commits(conversations):
    session = conversations.create()

    def concurrent_answer(query, scope):
        ask_turn(conversations, session.id, "Who is Tony Stark?", NAMES, grounded("Fixture fact."))
        return grounded("Old snapshot.")(query, scope)

    with pytest.raises(ConversationError, match="advanced"):
        ask_turn(conversations, session.id, "Who is Thor?", NAMES, concurrent_answer)
    current, messages = conversations.read(session.id)
    assert current.revision == 1 and messages[0].text == "Who is Tony Stark?"
    assert all(message.text != "Old snapshot." for message in messages)


def test_conversation_store_refuses_unrelated_sqlite_files(tmp_path):
    path = tmp_path / "knowledge.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE source_data (value TEXT)")
    original = path.read_bytes()
    with pytest.raises(ConversationError, match="Unsupported"):
        ConversationStore(path).create()
    assert path.read_bytes() == original


def test_cli_create_ask_retrieve_delete(tmp_path, monkeypatch, capsys):
    path = ["--memory-db", str(tmp_path / "new.sqlite")]
    monkeypatch.setattr(chat_cli, "registry", lambda _: ("fixture", NAMES))
    monkeypatch.setattr(
        chat_cli,
        "answer_query",
        lambda query, **kwargs: grounded("Fixture fact.")(
            query,
            kwargs["continuity"],
        ),
    )
    assert chat_cli.main([*path, "new", "--json"]) == 0
    identifier = json.loads(capsys.readouterr().out)["id"]
    assert chat_cli.main([*path, "ask", identifier, "Who is Thor?", "--json"]) == 0
    response = json.loads(capsys.readouterr().out)
    assert response["rag"]["status"] == "supported" and response["conversation_id"] == identifier
    assert chat_cli.main([*path, "show", identifier, "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["messages"][1]["id"] == response["assistant_message_id"]
    assert chat_cli.main([*path, "delete", identifier, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["deleted"]
