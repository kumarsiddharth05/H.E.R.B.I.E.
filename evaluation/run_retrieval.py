"""Evaluate preset retrieval modes against independently labeled local passages."""

import argparse
import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import mean, median
from time import perf_counter

from herbie.query_resolution import registry
from herbie.records import canonical_json
from herbie.retrieval import prepare, retrieve
from herbie.upstash_index import UpstashIndex, connect

MODES = (("dense", "rrf"), ("sparse", "rrf"), ("hybrid", "rrf"), ("hybrid", "dbsf"))


def evaluate(store, names, cases, mode, fusion):
    samples = []
    for case in cases:
        before = store.request_count
        start = perf_counter()
        result = retrieve(
            store, prepare(names, case["query"], mode=mode, fusion=fusion), candidates=20, limit=10
        )
        elapsed = (perf_counter() - start) * 1000
        ranks = [item.chunk_id for item in result.passages]
        gold = set(case["relevant"])
        actual_entities = {entity.entity_id for entity in result.resolved_entities}
        actual_ambiguous = {
            entity.entity_id
            for mention in result.mentions
            if mention.status == "ambiguous"
            for entity in mention.candidates
        }
        expected_filter = case["filter"]
        filter_match = result.metadata_filter == (
            f"(continuity = '{expected_filter}' OR continuity = 'mixed')"
            if expected_filter
            else None
        )
        samples.append(
            {
                "id": case["id"],
                "status": result.status,
                "error": result.error,
                "latency_ms": round(elapsed, 2),
                "requests": store.request_count - before,
                "ranked": ranks,
                "gold_count": len(gold),
                "recall_at_5": len(gold.intersection(ranks[:5])) / len(gold) if gold else None,
                "recall_at_10": len(gold.intersection(ranks)) / len(gold) if gold else None,
                "precision_at_5": len(gold.intersection(ranks[:5])) / 5 if gold else None,
                "reciprocal_rank_at_10": (
                    next((1 / i for i, key in enumerate(ranks, 1) if key in gold), 0)
                    if gold
                    else None
                ),
                "entity_correct": (
                    actual_entities == set(case["entities"])
                    and actual_ambiguous == set(case["ambiguous"])
                ),
                "continuity_correct": (
                    filter_match
                    and set(result.continuity.universes) == set(case["universes"])
                    and set(result.continuity.media)
                    == ({expected_filter} if expected_filter else set())
                ),
                "negative_returned_candidates": bool(ranks) if not gold else None,
            }
        )
    latencies = sorted(sample["latency_ms"] for sample in samples)
    metrics = {}
    for name in (
        "recall_at_5",
        "recall_at_10",
        "precision_at_5",
        "reciprocal_rank_at_10",
        "entity_correct",
        "continuity_correct",
    ):
        metrics[name] = mean(sample[name] for sample in samples if sample[name] is not None)
    return {
        "mode": mode,
        "fusion": fusion if mode == "hybrid" else None,
        **metrics,
        "p50_ms": median(latencies),
        "p95_ms": latencies[math.ceil(0.95 * len(cases)) - 1],
        "requests": sum(sample["requests"] for sample in samples),
        "failures": sum(sample["status"] == "technical_failure" for sample in samples),
        "negative_queries_with_candidates": sum(
            sample["negative_returned_candidates"] is True for sample in samples
        ),
        "cases": samples,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/module2-smoke.sqlite"))
    parser.add_argument("--labels", type=Path, default=Path("evaluation/retrieval_v1.json"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.labels.read_text(encoding="utf-8"))["cases"]
    with closing(sqlite3.connect(f"{args.db.resolve().as_uri()}?mode=ro", uri=True)) as db:
        ids = {key for (key,) in db.execute("SELECT chunk_id FROM chunks")}
    if not {key for case in cases for key in case["relevant"]} <= ids:
        parser.error("some independently labeled passages are absent from this SQLite corpus")
    owner, names = registry(args.db)
    if owner is None:
        parser.error("index the benchmark corpus before running live evaluation")
    with connect(15) as client:
        cloud = UpstashIndex(client, retries=1)
        cloud.ensure_collection(owner, create=False)
        preflight_requests = cloud.request_count
        rows = [evaluate(cloud, names, cases, mode, fusion) for mode, fusion in MODES]
    summary = {
        "schema_version": 1,
        "corpus_chunks": len(ids),
        "query_count": len(cases),
        "preflight_requests": preflight_requests,
        "runs": rows,
    }
    if args.output:
        args.output.write_text(canonical_json(summary) + "\n", encoding="utf-8")
    print(
        canonical_json(
            {
                **summary,
                "runs": [{k: v for k, v in row.items() if k != "cases"} for row in rows],
            }
        )
    )
    return int(any(row["failures"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
