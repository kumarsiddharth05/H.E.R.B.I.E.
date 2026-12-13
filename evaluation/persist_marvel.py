"""Import the confirmed staged batch into the active SQLite corpus."""

import argparse
import json
import sqlite3
from contextlib import closing, nullcontext
from pathlib import Path

from evaluation.upload_marvel import payloads
from herbie.api_models import ApiSettings
from herbie.index_corpus import corpus_id, preserve_upstash_passages, read_inputs
from herbie.local_api import configure_local
from herbie.model_first import compile_context
from herbie.query_resolution import registry, with_marvel_registry
from herbie.records import sha256
from herbie.upstash_index import UpstashIndex, connect

STAGED = Path("data/v33-staged.json")
MANIFEST = Path("data/v33-ingestion-manifest.json")
QUERIES = ("Compare Doctor Doom and Magneto", "How are Venom, Carnage and Toxin related?")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", type=Path, default=STAGED)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--query", action="append")
    args = parser.parse_args()
    configure_local(prefer_expanded_corpus=True)
    path = ApiSettings.from_environment().knowledge_db
    owner, names = registry(path)
    raw = args.staged.read_bytes().decode("utf-8")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if owner is None or sha256(raw) != manifest["batch_hash"]:
        raise ValueError("The staged pack or corpus does not match the insertion manifest")
    points = payloads(json.loads(raw)["passages"], owner)
    if {row["chunk_id"] for row in points.values()} != set(manifest["inserted_passage_ids"]):
        raise ValueError("The insertion manifest does not confirm the full batch")

    with connect(30) as client:
        store = UpstashIndex(client, retries=0)
        store.ensure_collection(owner, create=False)
        if store.namespace != manifest["namespace"]:
            raise ValueError("The active namespace does not match the insertion manifest")
        remote = store.manifest(owner)
        if any(remote.get(key) != row for key, row in points.items()):
            raise ValueError("Remote passage differs from the staged payload")
        with closing(sqlite3.connect(path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if corpus_id(db, create=False) != owner:
                raise ValueError("Corpus ownership changed before import")
            before = read_inputs(db, owner, "upstash").points
            preserve_upstash_passages(db, points)
            desired = read_inputs(db, owner, "upstash").points
            if desired != remote:
                raise ValueError("Local and remote snapshots differ. Import rolled back.")
        print(f"SQLite before {len(before)}, after {len(desired)}, remote {len(remote)}")

        for question in args.query or QUERIES:
            events = []
            _, evidence, *_ = compile_context(
                question,
                None,
                [],
                with_marvel_registry(names),
                lambda: nullcontext(store),
                lambda: 30,
                lambda phase, outcome, events=events, **values: events.append(
                    (phase, outcome, values)
                ),
            )
            details = next(
                values
                for phase, outcome, values in events
                if (phase, outcome) == ("retrieval", "complete")
            )
            selection = next(
                values
                for phase, outcome, values in events
                if (phase, outcome) == ("retrieval", "selection")
            )
            print(question, details["hybrid_searches"], selection["evidence_tokens"])
            for item in evidence.values():
                print(item.provenance["title"], item.provenance["section"], item.revision_id)
        print(f"Upstash operations: {store.request_count}")


if __name__ == "__main__":
    main()
