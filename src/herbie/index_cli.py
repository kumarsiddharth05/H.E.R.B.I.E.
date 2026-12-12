"""Validate and synchronize the SQLite corpus with its cloud vector index."""

import argparse
import os
import sqlite3
import sys
from contextlib import ExitStack, closing
from dataclasses import asdict
from pathlib import Path

from herbie.index_corpus import DENSE_TOKEN_LIMIT, UPSTASH_TOKEN_LIMIT, open_corpus
from herbie.index_sync import synchronize
from herbie.records import canonical_json
from herbie.upstash_index import UpstashIndex, connect
from herbie.vector_store import CloudError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--dry-run", action="store_true", help="Validate inputs without writes")
    modes.add_argument("--sync", action="store_true", help="Apply changes to the owned collection")
    parser.add_argument(
        "--remote", action="store_true", help="Fetch a read-only remote dry-run plan"
    )
    parser.add_argument("--db", type=Path, default=Path("data/knowledge.sqlite"))
    parser.add_argument("--provider", choices=("upstash", "qdrant"), default="upstash")
    parser.add_argument("--timeout", type=int, choices=range(1, 121), default=30, metavar="SECONDS")
    parser.add_argument("--retries", type=int, choices=range(4), default=2)
    parser.add_argument("--batch-size", type=int, choices=range(1, 65), default=16, metavar="N")
    args = parser.parse_args(argv)
    if args.sync and args.remote:
        parser.error("--remote is only for dry-runs. --sync already uses the cloud index.")
    try:
        remote = args.sync or args.remote
        with ExitStack() as stack:
            inputs, owner = stack.enter_context(
                open_corpus(args.db, write=args.sync, provider=args.provider)
            )
            report = {
                "chunks": len(inputs.points),
                "provider": args.provider,
                "dry_run": args.dry_run,
                "remote_checked": remote,
            }
            if args.provider == "upstash":
                report.update(
                    dense_token_limit=UPSTASH_TOKEN_LIMIT,
                    dense_input_byte_min=inputs.token_min,
                    dense_input_byte_max=inputs.token_max,
                )
            else:
                report.update(
                    dense_token_limit=DENSE_TOKEN_LIMIT,
                    dense_input_token_min=inputs.token_min,
                    dense_input_token_max=inputs.token_max,
                )
            if remote:
                if args.provider == "upstash":
                    cloud = UpstashIndex(stack.enter_context(connect(args.timeout)), args.retries)
                else:
                    from herbie.qdrant_index import CloudIndex, CloudSettings, new_client

                    settings = CloudSettings.from_env(os.environ)
                    client = stack.enter_context(closing(new_client(settings, args.timeout)))
                    cloud = CloudIndex(client, settings.collection, args.retries)
                plan = synchronize(
                    cloud, inputs.points, owner, batch_size=args.batch_size, dry_run=args.dry_run
                )
                if isinstance(cloud, UpstashIndex):
                    report.update(namespace=cloud.namespace or None)
                report.update(asdict(plan))
        print(canonical_json(report))
    except CloudError as exc:
        print(f"Indexing failed: {exc}", file=sys.stderr)
        return 1
    except ModuleNotFoundError:
        print(
            "Indexing failed: install the optional Qdrant adapter with .[qdrant]", file=sys.stderr
        )
        return 1
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError) as exc:
        print(f"Indexing failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
