"""Search the approved corpus and produce a citation-validated answer."""

import argparse
import sqlite3
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import httpx

from herbie.llm import generate
from herbie.llm_config import ADAPTERS, DEFAULT_MODELS, configured_targets, environment
from herbie.query_resolution import registry
from herbie.rag import DEFAULT_OUTPUT_TOKENS, STATUS_TEXT, RagResult, RagSettings, ground
from herbie.records import canonical_json
from herbie.retrieval import prepare, retrieve
from herbie.upstash_index import UpstashIndex, connect
from herbie.vector_store import CloudError

DEFAULT_DB = Path("data/knowledge.sqlite")
DEFAULT_SETTINGS = RagSettings()


def rag_targets(client, env, *, provider, model, fallback):
    primary, *alternatives = configured_targets(
        client, env, provider=provider, model=model, fallback=fallback
    )
    return (
        primary,
        *(
            target
            for target in alternatives
            if target.provider != "gemini"
            and not (
                target.provider == "openrouter"
                and (target.model or "").casefold() == DEFAULT_MODELS["openrouter"]
            )
        ),
    )


def find_evidence(query, db, *, continuity, candidates, limit, timeout, retries):
    start = perf_counter()
    result = prepare({}, query, requested=continuity)
    store = None
    try:
        owner, names = registry(db)
        result = prepare(names, query, requested=continuity)
        if not owner:
            raise CloudError("SQLite has no indexed corpus ownership ID")
        with connect(timeout) as client:
            store = UpstashIndex(client, retries)
            store.ensure_collection(owner, create=False)
            retrieve(store, result, candidates=candidates, limit=limit)
    except CloudError as exc:
        result.status = "technical_failure"
        result.error = str(exc)
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        result.status = "technical_failure"
        result.error = "Could not read the SQLite entity registry"
    return result, round((perf_counter() - start) * 1000, 2), store.request_count if store else 0


def answer_query(
    query: str,
    *,
    db: Path = DEFAULT_DB,
    continuity: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    fallback: bool | None = None,
    candidates: int = 20,
    limit: int = 6,
    retries: int = 0,
    settings: RagSettings = DEFAULT_SETTINGS,
) -> RagResult:
    result, elapsed, calls = find_evidence(
        query,
        db,
        continuity=continuity,
        candidates=candidates,
        limit=limit,
        timeout=settings.timeout,
        retries=retries,
    )
    with httpx.Client(follow_redirects=False) as client:
        targets = rag_targets(
            client,
            environment(),
            provider=provider,
            model=model,
            fallback=fallback,
        )
        return ground(
            result,
            lambda request: generate(request, targets, retries=retries),
            settings,
            retrieval_ms=elapsed,
            retrieval_requests=calls,
        )


def print_answer(response: RagResult) -> None:
    print(response.status.upper())
    if response.error:
        print(f"{response.error.code} · {response.error.message}")
    elif not response.claims:
        print(response.answer)
    else:
        if header := STATUS_TEXT.get(response.status):
            print(header)
        numbers = {ref: index for index, ref in enumerate(response.citations, start=1)}
        for claim in response.claims:
            prefix = "Inference: " if claim.kind == "inference" else ""
            refs = "".join(f"[{numbers[ref]}]" for ref in claim.refs)
            print(f"{prefix}{claim.text} {refs}")
        for component in response.unanswered:
            print(f"Evidence unavailable for: {component}")
        for ref, passage in response.citations.items():
            title = passage.provenance.get("title") or passage.chunk_id
            print(f"[{numbers[ref]}] {title} · {passage.source_url}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--continuity")
    parser.add_argument("--provider", choices=ADAPTERS)
    parser.add_argument("--model")
    parser.add_argument("--fallback", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--candidates", type=int, default=20)
    parser.add_argument("--limit", type=int, default=6)
    parser.add_argument("--context-tokens", type=int, default=6000)
    parser.add_argument("--output-tokens", type=int, default=DEFAULT_OUTPUT_TOKENS)
    parser.add_argument("--repairs", type=int, choices=(0, 1), default=1)
    parser.add_argument("--retries", type=int, choices=range(3), default=0)
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= min(8, args.candidates) or args.candidates > 50:
        parser.error("choose a limit from 1 to 8 and a candidate pool from that limit to 50")
    try:
        settings = RagSettings(args.context_tokens, args.output_tokens, args.timeout, args.repairs)
        response = answer_query(
            args.query,
            db=args.db,
            continuity=args.continuity,
            provider=args.provider,
            model=args.model,
            fallback=args.fallback,
            candidates=args.candidates,
            limit=args.limit,
            retries=args.retries,
            settings=settings,
        )
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(canonical_json(asdict(response)))
    else:
        print_answer(response)
    return int(response.status == "technical_failure")


if __name__ == "__main__":
    raise SystemExit(main())
