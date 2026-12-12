"""Answer a Marvel question with bounded evidence planning and grounded generation."""

import argparse
import sqlite3
from dataclasses import asdict
from pathlib import Path

import httpx

from herbie.agent import AgentLimits
from herbie.agent_runtime import cloud_answer as _cloud_answer
from herbie.agent_runtime import qualified_targets
from herbie.ask_cli import DEFAULT_DB, print_answer
from herbie.chat import ask_turn
from herbie.conversation import ConversationStore, HistoryBudget
from herbie.llm_config import ADAPTERS, environment
from herbie.query_resolution import registry
from herbie.rag import DEFAULT_OUTPUT_TOKENS, RagSettings
from herbie.records import canonical_json
from herbie.retrieval import prepare


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--knowledge-db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--conversation-id")
    parser.add_argument("--memory-db", type=Path, default=Path("data/conversations.sqlite"))
    parser.add_argument("--continuity")
    parser.add_argument("--history-turns", type=int, default=8)
    parser.add_argument("--history-bytes", type=int, default=4096)
    parser.add_argument("--max-searches", type=int, default=3)
    parser.add_argument("--max-generation-requests", type=int, default=3)
    parser.add_argument("--candidates", type=int, default=20)
    parser.add_argument("--limit", type=int, default=6)
    parser.add_argument("--context-tokens", type=int, default=6000)
    parser.add_argument("--output-tokens", type=int, default=DEFAULT_OUTPUT_TOKENS)
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--provider", choices=ADAPTERS)
    parser.add_argument("--model")
    parser.add_argument("--fallback", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        limits = AgentLimits(
            args.max_searches, args.max_generation_requests, args.candidates, args.limit
        )
        settings = RagSettings(args.context_tokens, args.output_tokens, args.timeout)
        history_budget = HistoryBudget(args.history_turns, args.history_bytes)
        owner, names = registry(args.knowledge_db)
        with httpx.Client(follow_redirects=False) as client:
            targets = qualified_targets(
                client,
                environment(),
                provider=args.provider,
                model=args.model,
                fallback=args.fallback,
            )
            run = None

            def answer(question, scope):
                nonlocal run
                query = prepare(names, question, requested=scope)
                run = _cloud_answer(query, owner, targets, limits, settings, names)
                return run.rag

            turn = None
            if args.conversation_id:
                turn = ask_turn(
                    ConversationStore(args.memory_db),
                    args.conversation_id,
                    args.question,
                    names,
                    answer,
                    budget=history_budget,
                    requested=args.continuity,
                )
                response = turn.rag
            else:
                response = answer(args.question, args.continuity)
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, sqlite3.Error):
        parser.error("Could not open the SQLite knowledge or conversation store")

    if args.json:
        if turn is None:
            print(canonical_json(asdict(run)))
        else:
            print(
                canonical_json(
                    {
                        "schema_version": 1,
                        "turn": asdict(turn),
                        "limits": asdict(limits),
                        "searches": [asdict(step) for step in run.searches] if run else [],
                        "parts": [asdict(part) for part in run.parts] if run else [],
                        "sources": [asdict(source) for source in run.sources] if run else [],
                        "search_stop": run.search_stop if run else "conversation_clarification",
                    }
                )
            )
    elif response is not None:
        print_answer(response)
    else:
        print(turn.answer)
    return int(response is not None and response.status == "technical_failure")


if __name__ == "__main__":
    raise SystemExit(main())
