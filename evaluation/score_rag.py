"""Score a saved pilot against frozen questions and a separate claim review."""

import argparse
import hashlib
import json
from math import ceil
from pathlib import Path
from statistics import median

from herbie.rag import ABSTENTIONS, HYPOTHETICAL, check_draft
from herbie.records import canonical_json


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def score(fixture, run, manual):
    names = (
        "correctness",
        "reference_validity",
        "semantic_support",
        "unsupported_claims",
        "continuity",
        "abstention",
        "inferences",
    )
    metrics = {name: [0, 0] for name in names}

    def record(name, passes):
        if type(passes) is not bool:
            raise ValueError(f"expected a Boolean review field for {name}")
        metrics[name][0] += passes
        metrics[name][1] += 1

    rows = {row["id"]: row for row in run["results"]}
    cases = {case["id"]: case for case in fixture["cases"]}
    if not rows or set(rows) != set(manual) or not set(rows) <= set(cases):
        raise ValueError("review must cover each evaluated case exactly")
    failures = {}
    for key, row in rows.items():
        case, review = cases[key], manual[key]
        expected, status = case["status"], row["status"]
        claims = row["claims"]
        if len(claims) != len(review["claim_support"]):
            raise ValueError(f"claim review length differs for {key}")
        issues = []
        if expected not in ABSTENTIONS and expected != "speculative":
            correct = status == expected and review["correct"]
            record("correctness", correct)
            if not correct:
                issues.append("answer correctness")
        elif expected == "speculative" and (status != expected or not review["correct"]):
            issues.append("hypothetical response")
        if expected in ABSTENTIONS:
            abstained = status == expected and not claims
            record("abstention", abstained)
            if not abstained:
                issues.append("abstention")
        if "continuity" in case:
            record("continuity", review["continuity"])
            if not review["continuity"]:
                issues.append("continuity")
        evidence = {item["id"]: item["passage"] for item in row["evidence"]}
        if status != "technical_failure":
            check_draft(
                {"status": status, "claims": claims},
                evidence,
                bool(HYPOTHETICAL.search(row["retrieval"]["normalized_query"])),
            )
        for claim, supported in zip(claims, review["claim_support"], strict=True):
            for ref in claim["refs"]:
                valid = ref in evidence and row["citations"].get(ref) == evidence[ref]
                record("reference_validity", valid)
                if not valid:
                    issues.append("reference validity")
            if not claim["refs"]:
                record("reference_validity", False)
                issues.append("missing references")
            if claim["kind"] == "fact":
                record("semantic_support", supported)
                record("unsupported_claims", not supported)
                if not supported:
                    issues.append("unsupported factual claim")
            else:
                record("inferences", supported)
                if not supported:
                    issues.append("unsupported inference")
        if status == "technical_failure":
            issues.append("handled technical failure")
        if issues:
            failures[key] = sorted(set(issues))

    elapsed = sorted(max(0, row["total_ms"] - row["pacing_ms"]) for row in rows.values())
    return {
        "completed": len(rows),
        "labeled": len(cases),
        "metrics": {name: {"numerator": n, "denominator": d} for name, (n, d) in metrics.items()},
        "failures": failures,
        "retrieval_requests": run["retrieval_requests"],
        "generation_requests": run["generation_requests"],
        "reported_tokens": sum(
            (row["usage"] or {}).get("total_tokens") or 0 for row in rows.values()
        ),
        "cases_with_incomplete_usage": sum(
            bool(row["generation_requests"] and not row["usage_complete"]) for row in rows.values()
        ),
        "median_latency_ms_excluding_evaluation_pacing": round(median(elapsed), 2),
        "p95_latency_ms_excluding_evaluation_pacing": round(
            elapsed[ceil(len(elapsed) * 0.95) - 1], 2
        ),
        "median_retrieval_ms": round(median(row["retrieval_ms"] for row in rows.values()), 2),
        "median_generation_ms_excluding_evaluation_pacing": round(
            median(max(0, row["generation_ms"] - row["pacing_ms"]) for row in rows.values()), 2
        ),
        "median_validation_ms": round(median(row["validation_ms"] for row in rows.values()), 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("--labels", type=Path, default=Path("evaluation/rag_v1.json"))
    args = parser.parse_args()
    review = load(args.review)
    if hashlib.sha256(args.run.read_bytes()).hexdigest() != review["run_sha256"]:
        parser.error("claim review does not match the saved run checksum")
    print(canonical_json(score(load(args.labels), load(args.run), review["cases"])))


if __name__ == "__main__":
    main()
