"""Acquire a bounded batch and publish an atomic JSON snapshot."""

import argparse
import json
import math
import os
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile

from herbie.wikipedia import AcquisitionError, Document, WikipediaClient

MAX_SEEDS = 15


def read_seeds(path: Path) -> list[str]:
    seeds = {}
    with path.open(encoding="utf-8-sig") as source:
        for line in source:
            title = line.strip()
            if not title or title.startswith("#"):
                continue
            if "|" in title or len(title) > 255:
                raise ValueError("Use one Wikipedia title per line (up to 255 characters)")
            seeds[title] = None
            if len(seeds) > MAX_SEEDS:
                raise ValueError(f"Supply at most {MAX_SEEDS} unique seed titles per run")
    if not seeds:
        raise ValueError("Seed file has no article titles")
    return list(seeds)


def save_snapshot(path: Path, documents: list[Document]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
        ) as stream:
            temporary = Path(stream.name)
            snapshot = {"schema_version": 1, "documents": [asdict(doc) for doc in documents]}
            json.dump(snapshot, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=Path, default=Path("data/seeds.txt"))
    parser.add_argument("--output", type=Path, default=Path("data/wikipedia.json"))
    parser.add_argument("--contact", default=os.getenv("HERBIE_WIKIMEDIA_CONTACT", ""))
    parser.add_argument("--timeout", type=float, default=10, help="Socket timeout in seconds")
    parser.add_argument("--retries", type=int, choices=range(4), default=2)
    args = parser.parse_args(argv)
    contact = args.contact.strip()
    if not contact or not contact.isascii() or not contact.isprintable():
        parser.error("provide an ASCII contact URL or email via --contact or the environment")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be positive and finite")
    try:
        if args.seeds.resolve() == args.output.resolve():
            raise ValueError("Seed and output paths must differ")
        seeds = read_seeds(args.seeds)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    client = WikipediaClient(contact, args.timeout, args.retries)
    documents = []
    ids: set[str] = set()
    hashes: set[str] = set()
    failed = duplicates = attempted = 0
    for title in seeds:
        attempted += 1
        try:
            document = client.fetch(title)
        except AcquisitionError as exc:
            failed += 1
            print(f"{title!r}: {exc}", file=sys.stderr)
            if exc.stop_batch:
                break
            continue
        if document.document_id in ids or document.content_hash in hashes:
            duplicates += 1
            continue
        ids.add(document.document_id)
        hashes.add(document.content_hash)
        documents.append(document)

    if documents:
        try:
            save_snapshot(args.output, documents)
        except OSError as exc:
            print(f"Could not publish snapshot: {exc}", file=sys.stderr)
            return 1
    print(
        f"Saved {len(documents)} documents; {duplicates} duplicates; {failed} failures; "
        f"attempted {attempted}/{len(seeds)} titles."
    )
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
