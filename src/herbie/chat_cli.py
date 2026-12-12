"""Create, inspect, continue, or delete a local H.E.R.B.I.E. conversation."""

import argparse
import sqlite3
from dataclasses import asdict
from pathlib import Path

from herbie.ask_cli import DEFAULT_DB, answer_query, print_answer
from herbie.chat import ask_turn
from herbie.conversation import ConversationStore, HistoryBudget
from herbie.llm_config import ADAPTERS
from herbie.query_resolution import registry
from herbie.rag import DEFAULT_OUTPUT_TOKENS, RagSettings
from herbie.records import canonical_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--memory-db", type=Path, default=Path("data/conversations.sqlite"))
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("new", help="Create a conversation and print its ID")
    show = commands.add_parser("show", help="Read recent messages from a conversation")
    delete = commands.add_parser("delete", help="Delete a conversation and all its messages")
    ask = commands.add_parser("ask", help="Add a grounded question and answer to a conversation")
    for command in (show, delete, ask):
        command.add_argument("conversation_id")
    for command in (new, show, ask, delete):
        command.add_argument("--json", action="store_true")
    show.add_argument("--limit", type=int, default=50)
    ask.add_argument("question")
    ask.add_argument("--knowledge-db", type=Path, default=DEFAULT_DB)
    ask.add_argument("--continuity")
    ask.add_argument("--history-turns", type=int, default=8)
    ask.add_argument("--history-bytes", type=int, default=4096)
    ask.add_argument("--context-tokens", type=int, default=6000)
    ask.add_argument("--output-tokens", type=int, default=DEFAULT_OUTPUT_TOKENS)
    ask.add_argument("--timeout", type=int, default=30)
    ask.add_argument("--provider", choices=ADAPTERS)
    ask.add_argument("--model")
    ask.add_argument("--fallback", action=argparse.BooleanOptionalAction, default=None)
    args = parser.parse_args(argv)
    store = ConversationStore(args.memory_db)

    try:
        if args.command == "new":
            conversation = store.create()
            print(canonical_json(asdict(conversation)) if args.json else conversation.id)
        elif args.command == "show":
            conversation, messages = store.read(args.conversation_id, limit=args.limit)
            if args.json:
                print(
                    canonical_json(
                        {
                            "conversation": asdict(conversation),
                            "messages": [asdict(message) for message in messages],
                        }
                    )
                )
            else:
                print(conversation.id)
                for message in messages:
                    print(f"{message.role}: {message.text}")
        elif args.command == "delete":
            store.delete(args.conversation_id)
            result = {"conversation_id": args.conversation_id, "deleted": True}
            print(canonical_json(result) if args.json else f"Deleted {args.conversation_id}.")
        else:
            return _ask(args, store)
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, sqlite3.Error):
        parser.error("Could not open or update the SQLite conversation or knowledge store")
    return 0


def _ask(args, store: ConversationStore) -> int:
    budget = HistoryBudget(args.history_turns, args.history_bytes)
    settings = RagSettings(args.context_tokens, args.output_tokens, args.timeout)
    _, names = registry(args.knowledge_db)
    turn = ask_turn(
        store,
        args.conversation_id,
        args.question,
        names,
        lambda query, scope: answer_query(
            query,
            db=args.knowledge_db,
            continuity=scope,
            provider=args.provider,
            model=args.model,
            fallback=args.fallback,
            settings=settings,
        ),
        budget=budget,
        requested=args.continuity,
    )
    if args.json:
        print(canonical_json(asdict(turn)))
    elif turn.rag is not None:
        print_answer(turn.rag)
    else:
        print(turn.answer)
    return int(turn.status == "technical_failure")


if __name__ == "__main__":
    raise SystemExit(main())
