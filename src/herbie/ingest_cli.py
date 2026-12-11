"""Normalize acquisition snapshots and update the local retrieval corpus."""

import argparse
import math
import os
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path

from herbie.ingestion import ingest
from herbie.records import canonical_json, load_snapshot
from herbie.wikidata import fetch_entities
from herbie.wikipedia import AcquisitionError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Acquisition snapshot")
    parser.add_argument("--db", type=Path, default=Path("data/knowledge.sqlite"))
    parser.add_argument(
        "--prune", action="store_true", help="Delete sources absent from a complete snapshot"
    )
    parser.add_argument(
        "--wikidata-title",
        action="append",
        default=[],
        help="Exact source title to enrich; repeatable",
    )
    parser.add_argument("--contact", default=os.getenv("HERBIE_WIKIMEDIA_CONTACT", ""))
    parser.add_argument("--timeout", type=float, default=10)
    parser.add_argument("--retries", type=int, choices=range(4), default=2)
    args = parser.parse_args(argv)
    contact = args.contact.strip()
    if args.wikidata_title and (not contact or not contact.isascii() or not contact.isprintable()):
        parser.error("provide an ASCII contact URL or email for Wikimedia access")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be positive and finite")
    try:
        if args.input.resolve() == args.db.resolve():
            raise ValueError("input and database paths must differ")
        sources = load_snapshot(args.input)
        titles = set(args.wikidata_title)
        if titles - {source.title for source in sources.values()}:
            raise ValueError("Wikidata titles must match source titles exactly")
        enriched = fetch_entities(titles, contact, args.timeout, args.retries) if titles else {}
        result = ingest(args.db, sources, enriched, prune=args.prune)
    except (AcquisitionError, OSError, ValueError, sqlite3.Error, RecursionError) as exc:
        print(f"Ingestion failed: {exc}", file=sys.stderr)
        return 1
    print(
        canonical_json(
            {
                **asdict(result),
                "wikidata_requested": len(titles),
                "wikidata_matched": sorted(enriched),
                "wikidata_unmatched": sorted(titles - enriched.keys()),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
