"""Run the same pre-authored cases on explicitly confirmed free cloud targets."""

import argparse
import json
import re
from dataclasses import asdict
from pathlib import Path
from statistics import median

import httpx

from herbie.llm import GenerationRequest, Message, generate
from herbie.llm_config import ADAPTERS, configured_targets, environment
from herbie.llm_providers import NIM_LIGHTNING, NIM_SUPER, OPENROUTER_ULTRA
from herbie.records import canonical_json

PILOT = (
    ("groq", "openai/gpt-oss-120b"),
    ("gemini", "gemini-3.8-flash"),
    ("openrouter", "nvidia/nemotron-3.5-super-vl:free"),
    ("openrouter", OPENROUTER_ULTRA),
    ("nvidia", NIM_LIGHTNING),
    ("nvidia", NIM_SUPER),
)
PROMPT_ONLY = {NIM_LIGHTNING, OPENROUTER_ULTRA}
STOP_PROVIDER = {"authentication", "billing", "rate_limit", "timeout"}
QUOTA_HEADERS = {
    "retry-after",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-ratelimit-reset",
    *(
        f"x-ratelimit-{field}-{window}"
        for field in ("limit", "remaining", "reset")
        for window in ("requests", "tokens")
    ),
}


def recommendation(
    reports: list[dict],
    common_ids: set[str],
    *,
    required_targets: set[tuple[str, str]] | None = None,
) -> dict | None:
    if not common_ids:
        return None
    measured = []
    eligible = []
    for report in reports:
        cases = {row["case_id"]: row for row in report.get("cases", [])}
        if not common_ids <= cases.keys():
            continue
        shared = [cases[case_id] for case_id in common_ids]
        if not all(
            row["status"] == "ok" and any(a["requested"] for a in row["attempts"]) for row in shared
        ):
            continue
        measured.append(report)
        if all(row["pass"] for row in shared) and cases.get("structured_native", {}).get("pass"):
            latency = median(row["latency_ms"] for row in shared)
            eligible.append((latency, report["provider"], report["model"]))
    observed = {(row["provider"], row["model"]) for row in measured}
    if len(observed) < 2 or not eligible or (required_targets and not required_targets <= observed):
        return None
    eligible.sort()
    latency, provider, model = eligible[0]
    if len(eligible) > 1 and eligible[1][0] == latency:
        return None
    return {"provider": provider, "model": model, "shared_latency_p50_ms": latency}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", action="append", choices=ADAPTERS)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--smoke", action="store_true", help="Run only the first exact-text case")
    scope.add_argument("--case", help="Run one named fixture without changing the benchmark")
    parser.add_argument(
        "--capture-output",
        action="store_true",
        help="Include generated content for a single synthetic diagnostic case",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--max-requests",
        type=int,
        choices=range(1, 65),
        default=48,
        metavar="N",
        help="Hard cap on inference requests across the selected targets",
    )
    parser.add_argument("--timeout", type=int, choices=range(1, 121), default=20, metavar="SECONDS")
    args = parser.parse_args()
    cases = json.loads(Path("evaluation/llm_v1.json").read_text(encoding="utf-8"))["cases"]
    if args.capture_output and not args.case:
        parser.error("--capture-output requires one named synthetic case")
    if args.smoke:
        cases = cases[:1]
    elif args.case:
        cases = [case for case in cases if case["id"] == args.case]
        if not cases:
            parser.error("unknown case ID")
    env = environment()
    reports = []
    blocked = set()
    requests_left = args.max_requests
    quota_headers: dict[str, str] = {}

    def capture_quota(response: httpx.Response) -> None:
        for name, value in response.headers.items():
            if name in QUOTA_HEADERS and re.fullmatch(r"[0-9hms.\-]{1,40}", value):
                quota_headers[name] = value

    with httpx.Client(follow_redirects=False, event_hooks={"response": [capture_quota]}) as client:
        for provider, model in PILOT:
            if args.provider and provider not in args.provider:
                continue
            if provider in blocked:
                reports.append(
                    {
                        "provider": provider,
                        "model": model,
                        "status": "skipped",
                        "reason": "Previous request hit an account, quota, or timeout stop",
                    }
                )
                continue
            (target,) = configured_targets(
                client, env, provider=provider, model=model, fallback=False
            )
            if target.adapter is None:
                key = ADAPTERS[provider][1]
                reason = (
                    target.configuration_issue
                    if env.get(key, "").strip()
                    else f"{key} is not configured"
                )
                reports.append(
                    {"provider": provider, "model": model, "status": "skipped", "reason": reason}
                )
                continue
            rows = []
            target_cases = [
                case for case in cases if model not in PROMPT_ONLY or case["mode"] != "native"
            ]
            if len(target_cases) > requests_left:
                reports.append(
                    {
                        "provider": provider,
                        "model": model,
                        "status": "skipped",
                        "reason": "Remaining request budget cannot cover the selected cases",
                    }
                )
                continue
            for case in target_cases:
                quota_headers.clear()
                result = generate(
                    GenerationRequest(
                        tuple(Message(**message) for message in case["messages"]),
                        max_output_tokens=512,
                        timeout=args.timeout,
                        mode=case["mode"],
                        schema=case.get("schema"),
                    ),
                    [target],
                    retries=0,
                )
                actual = (
                    result.content.strip() if isinstance(result.content, str) else result.content
                )
                record = asdict(result)
                requests_left -= sum(attempt["requested"] for attempt in record["attempts"])
                if not args.capture_output:
                    del record["content"]
                if quota_headers:
                    record["quota_headers"] = quota_headers.copy()
                rows.append(
                    {
                        "case_id": case["id"],
                        "category": case.get("category", case["mode"]),
                        "pass": result.status == "ok" and actual == case["expected"],
                        **record,
                    }
                )
                if result.error and result.error.code in STOP_PROVIDER:
                    blocked.add(provider)
                    break
            reports.append(
                {
                    "provider": provider,
                    "model": target.model,
                    "status": "measured",
                    "cases": rows,
                    "passed": sum(row["pass"] for row in rows),
                    "case_count": len(rows),
                    "native_case_skipped": not args.smoke and model in PROMPT_ONLY,
                    "complete": len(rows) == len(target_cases),
                    "requests": sum(
                        attempt["requested"] for row in rows for attempt in row["attempts"]
                    ),
                    "latency_p50_ms": median(row["latency_ms"] for row in rows),
                }
            )
    record = {
        "schema_version": 1,
        "run_type": "smoke" if args.smoke else "diagnostic" if args.case else "evaluation",
        "providers": reports,
        "request_budget": args.max_requests,
        "requests_used": args.max_requests - requests_left,
        "request_timeout_seconds": args.timeout,
        "recommended_default": None
        if args.smoke or args.case
        else recommendation(
            reports,
            {case["id"] for case in cases if case["mode"] != "native"},
            required_targets=set(PILOT),
        ),
    }
    if args.output:
        args.output.write_text(canonical_json(record) + "\n", encoding="utf-8")
    print(canonical_json(record))
    measured = [report for report in reports if report["status"] == "measured"]
    if not measured:
        return 2
    return int(
        any(
            not report["complete"] or report["passed"] != report["case_count"]
            for report in measured
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
