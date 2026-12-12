"""Search the indexed H.E.R.B.I.E. corpus without mutating it."""

import argparse
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path

from herbie.query_resolution import registry
from herbie.records import canonical_json
from herbie.retrieval import prepare, retrieve
from herbie.upstash_index import UpstashIndex, connect
from herbie.vector_store import CloudError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--db", type=Path, default=Path("data/knowledge.sqlite"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--mode", choices=("hybrid", "dense", "sparse"), default="hybrid")
    parser.add_argument("--fusion", choices=("rrf", "dbsf"), default="rrf")
    parser.add_argument("--continuity")
    parser.add_argument("--candidates", type=int, choices=range(1, 51), default=20, metavar="N")
    parser.add_argument("--limit", type=int, choices=range(1, 9), default=6, metavar="N")
    parser.add_argument("--timeout", type=int, choices=range(1, 121), default=15, metavar="SECONDS")
    parser.add_argument("--retries", type=int, choices=range(4), default=2)
    args = parser.parse_args(argv)
    if args.limit > args.candidates:
        parser.error("--limit cannot exceed --candidates")
    try:
        result = prepare(
            {}, args.query, requested=args.continuity, mode=args.mode, fusion=args.fusion
        )
    except ValueError as exc:
        parser.error(str(exc))
    try:
        owner, names = registry(args.db)
        result = prepare(
            names,
            args.query,
            requested=args.continuity,
            mode=args.mode,
            fusion=args.fusion,
        )
        if not owner:
            raise CloudError("SQLite has no indexed corpus ownership ID")
        with connect(args.timeout) as client:
            store = UpstashIndex(client, args.retries)
            store.ensure_collection(owner, create=False)
            retrieve(store, result, candidates=args.candidates, limit=args.limit)
    except CloudError as exc:
        result.status = "technical_failure"
        result.error = str(exc)
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        result.status = "technical_failure"
        result.error = "Could not read the SQLite entity registry"

    if args.json:
        print(canonical_json(asdict(result)))
    else:
        print(f"{result.status.upper()} · {result.normalized_query}")
        if result.error:
            print(result.error, file=sys.stderr)
        for warning in result.warnings:
            print(f"Warning: {warning}")
        for item in result.passages:
            print(
                f"\n{item.rank}. {item.provenance.get('title', item.chunk_id)} ({item.score:.4g})"
            )
            print(item.source_url)
            print(item.content)
    return int(result.status == "technical_failure")


if __name__ == "__main__":
    raise SystemExit(main())
