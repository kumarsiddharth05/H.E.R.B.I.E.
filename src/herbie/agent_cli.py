"""Answer a Marvel question with bounded evidence planning and grounded generation."""

import argparse
import sqlite3
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import httpx

from herbie.agent import AgentLimits, AgentRun, plan_agent, run_agent
from herbie.ask_cli import DEFAULT_DB, print_answer, rag_targets
from herbie.chat import ask_turn
from herbie.conversation import ConversationStore, HistoryBudget
from herbie.llm import generate
from herbie.llm_config import ADAPTERS, DEFAULT_MODELS, environment
from herbie.query_resolution import registry
from herbie.rag import DEFAULT_OUTPUT_TOKENS, RagSettings, ground
from herbie.records import canonical_json
from herbie.retrieval import prepare
from herbie.upstash_index import UpstashIndex, connect
from herbie.vector_store import CloudError


def _cloud_answer(query, owner, targets, limits, settings, names):
    start = perf_counter()
    plan = plan_agent(query, names)
    if plan.clarification:
        return run_agent(
            query, None, targets, limits=limits, settings=settings, names=names, plan=plan
        )
    store = None
    try:
        if not owner:
            raise CloudError("SQLite has no indexed corpus ownership ID")
        with connect(settings.timeout) as client:
            store = UpstashIndex(client, retries=0)
            store.ensure_collection(owner, create=False)
            return run_agent(
                query,
                store,
                targets,
                limits=limits,
                settings=settings,
                prior_retrieval_requests=store.request_count,
                prior_retrieval_ms=(perf_counter() - start) * 1000,
                names=names,
                plan=plan,
            )
    except CloudError as exc:
        query.status, query.error = "technical_failure", str(exc)
        rag = ground(
            query,
            lambda request: generate(request, ()),
            settings,
            retrieval_ms=(perf_counter() - start) * 1000,
            retrieval_requests=store.request_count if store else 0,
        )
        return AgentRun(rag, limits, parts=plan.parts)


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
            primary, *alternatives = rag_targets(
                client,
                environment(),
                provider=args.provider,
                model=args.model,
                fallback=args.fallback,
            )
            targets = (
                primary,
                *(
                    target
                    for target in alternatives
                    if target.provider == "groq" and target.model == DEFAULT_MODELS["groq"]
                ),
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
