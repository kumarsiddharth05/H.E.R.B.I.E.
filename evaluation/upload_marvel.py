"""Append a previously staged Marvel batch to the active V3 index."""

import argparse
import json
from contextlib import nullcontext
from pathlib import Path

from herbie.api_models import ApiSettings
from herbie.index_corpus import INDEX_SCHEMA_VERSION, point_id
from herbie.local_api import configure_local
from herbie.model_first import compile_context
from herbie.normalize import TOKEN
from herbie.query_resolution import registry, with_marvel_registry
from herbie.records import sha256
from herbie.upstash_index import UpstashIndex, connect, unpack, validate_text, wait_for
from herbie.vector_store import CloudError


class UploadStopped(RuntimeError):
    pass


BATCH_SIZE = 32
QUERIES = (
    "Who created Deadpool?",
    "Tell me about Galactus",
    "Tell me about Doctor Doom",
    "Tell me about Magneto",
    "Compare Doctor Doom and Magneto",
    "Tell me about Venom",
    "Tell me about Carnage",
    "Tell me about Toxin",
    "How are Venom, Carnage and Toxin related?",
)


def payloads(rows, owner):
    if not 0 < len(rows) <= 500:
        raise ValueError("Expected a staged batch of 1–500 passages")
    points = {}
    for row in rows:
        text = row["text"]
        validate_text(text)
        if row["content_hash"] != sha256(text):
            raise ValueError("Staged content hash mismatch")
        identifier = row["passage_id"]
        key = point_id(identifier)
        if key in points:
            raise ValueError("Duplicate staged passage identifier")
        provenance = {
            name: row[name]
            for name in (
                "document_id",
                "title",
                "source_url",
                "revision_id",
                "revision_url",
                "source_type",
                "license",
                "license_url",
                "attribution",
                "attribution_url",
                "retrieved_at",
            )
        }
        provenance.update(section=row["section_title"], extraction_scope="section")
        points[key] = {
            "chunk_id": identifier,
            "content_hash": row["content_hash"],
            "text": text,
            "entity_id": row["entity_id"],
            "continuity": row["continuity"],
            "provenance": provenance,
            "dense_input_bytes": len(text.encode()),
            "estimated_tokens": len(TOKEN.findall(text)),
            "document_id": row["document_id"],
            "revision_id": row["revision_id"],
            "source_url": row["source_url"],
            "corpus_id": owner,
            "index_schema_version": INDEX_SCHEMA_VERSION,
        }
    return points


def run(staged, manifest_path, allowance, verify_only):
    configure_local(prefer_expanded_corpus=True)
    owner, names = registry(ApiSettings.from_environment().knowledge_db)
    if owner is None:
        raise ValueError("Active corpus has no namespace owner")
    raw = staged.read_bytes()
    points = payloads(json.loads(raw)["passages"], owner)
    batch_hash = sha256(raw.decode("utf-8"))
    manifest = {
        "batch_hash": batch_hash,
        "namespace": None,
        "status": "pending",
        "inserted_passage_ids": [],
        "already_present_passage_ids": [],
        "unconfirmed_passage_ids": [],
        "retrieval": [],
        "operations": 0,
    }
    prior = {}
    if manifest_path.exists():
        prior = json.loads(manifest_path.read_text(encoding="utf-8"))
        if prior.get("batch_hash") == batch_hash:
            manifest["inserted_passage_ids"] = prior["inserted_passage_ids"]

    if verify_only and set(manifest["inserted_passage_ids"]) | set(
        prior.get("already_present_passage_ids", [])
    ) != {row["chunk_id"] for row in points.values()}:
        raise ValueError("Verify-only requires confirmation for every staged passage")
    if verify_only:
        manifest["already_present_passage_ids"] = prior["already_present_passage_ids"]

    def save():
        manifest["operations"] = previous_operations + store.request_count
        temp = manifest_path.with_suffix(".tmp")
        temp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        temp.replace(manifest_path)

    with connect(30) as client:
        store = UpstashIndex(client, retries=0)
        previous_operations = prior.get("operations", 0) if manifest["inserted_passage_ids"] else 0

        def guard(_):
            if store.request_count > allowance:
                raise UploadStopped("Owner-confirmed request budget reached")

        def stop_on_limit(response):
            if response.status_code in {402, 403, 429}:
                raise UploadStopped(f"Upstash returned HTTP {response.status_code}")

        client._client.event_hooks["request"].append(guard)
        client._client.event_hooks["response"].insert(0, stop_on_limit)
        pending = {}
        try:
            store.ensure_collection(owner, create=False)
            manifest["namespace"] = store.namespace
            if verify_only and prior["namespace"] != store.namespace:
                raise CloudError("Active namespace does not match the insertion manifest")
            keys = [] if verify_only else list(points)
            inserts = set(manifest["inserted_passage_ids"])
            for start in range(0, len(keys), BATCH_SIZE):
                batch = keys[start : start + BATCH_SIZE]
                existing = store.fetch(batch)
                for key, record in existing.items():
                    expected = points[key]
                    actual = unpack(record)
                    if actual != expected:
                        raise CloudError("Existing staged point differs. No overwrite attempted")
                    if expected["chunk_id"] not in inserts:
                        manifest["already_present_passage_ids"].append(expected["chunk_id"])
                pending = {key: points[key] for key in batch if key not in existing}
                manifest["unconfirmed_passage_ids"] = [row["chunk_id"] for row in pending.values()]
                save()
                if pending:
                    store.embed(pending)
                    manifest["inserted_passage_ids"].extend(
                        row["chunk_id"] for row in pending.values()
                    )
                manifest["unconfirmed_passage_ids"] = []
                save()
                print(f"Verified {min(start + BATCH_SIZE, len(keys))}/{len(keys)}", flush=True)
            wait_for(store.ready, "completion of staged vector indexing")
            manifest["status"] = "indexed"
            save()
            for query in QUERIES:
                events = []
                result = compile_context(
                    query,
                    None,
                    [],
                    with_marvel_registry(names),
                    lambda: nullcontext(store),
                    lambda: 30,
                    lambda phase, outcome, events=events, **values: events.append(
                        {"phase": phase, "outcome": outcome, **values}
                    ),
                )
                admitted = [
                    {
                        "id": p.chunk_id,
                        "title": p.provenance["title"],
                        "section": p.provenance["section"],
                        "revision": p.revision_id,
                        "source_url": p.source_url,
                        "revision_url": p.provenance.get("revision_url"),
                        "license": p.provenance.get("license"),
                        "entity_id": p.entity_id,
                    }
                    for p in result[1].values()
                ]
                manifest["retrieval"].append(
                    {"query": query, "admitted": admitted, "events": events}
                )
                save()
            manifest["status"] = "complete"
        except (CloudError, UploadStopped) as exc:
            manifest["status"] = "interrupted"
            manifest["error"] = str(exc)
            raise
        finally:
            save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", type=Path, default=Path("data/v33-staged.json"))
    parser.add_argument("--manifest", type=Path, default=Path("data/v33-ingestion-manifest.json"))
    parser.add_argument("--confirmed-operation-budget", type=int, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    try:
        run(args.staged, args.manifest, args.confirmed_operation_budget, args.verify_only)
    except (CloudError, UploadStopped) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
