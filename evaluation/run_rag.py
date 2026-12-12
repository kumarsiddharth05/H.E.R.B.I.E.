"""Collect bounded live RAG pilot results for independent claim review."""

import argparse
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter, sleep

import httpx

from herbie.llm import generate
from herbie.llm_config import DEFAULT_MODELS, configured_targets, environment
from herbie.query_resolution import registry
from herbie.rag import DEFAULT_OUTPUT_TOKENS, RagSettings, ground
from herbie.records import canonical_json
from herbie.retrieval import prepare, retrieve
from herbie.upstash_index import UpstashIndex, connect

LABELS = Path("evaluation/rag_v1.json")
STOP = {"authentication", "billing", "rate_limit", "timeout", "configuration"}
# Pilot prompts observed below 2,100 tokens with the fixed evidence budget.
# Reserve additional prompt headroom and the entire possible completion.
PROMPT_RESERVE = 2700
COMPACT_PROMPT_RESERVE = 1600
OPENROUTER_ROOT = "https://openrouter.ai/api/v1/"


def approved_cases(db: Path, labels: Path = LABELS) -> list[dict]:
    cases = json.loads(labels.read_text(encoding="utf-8"))["cases"]
    with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        ids = [key for (key,) in connection.execute("SELECT chunk_id FROM chunks")]
    if len(ids) != 36 or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("expected the 36-chunk corpus and unique case IDs")
    for case in cases:
        for prefix in case["evidence"]:
            if sum(key.startswith(prefix) for key in ids) != 1:
                raise ValueError(f"invalid gold evidence prefix in {case['id']}")
    return cases


class RateBudget:
    def __init__(
        self,
        maximum: int,
        tokens: int,
        output_tokens: int,
        *,
        prompt_reserve: int = PROMPT_RESERVE,
        minimum_interval: float = 2.1,
    ):
        self.maximum = maximum
        self.tokens = tokens
        self.reserve = prompt_reserve + output_tokens
        self.minimum_interval = minimum_interval
        self.calls = 0
        self.tokens_used = 0
        self.reasoning_tokens = []
        self.provider_errors = []
        self.last_call = 0.0
        self.cooldown_until = 0.0
        self.pacing_ms = 0.0

    def response(self, response: httpx.Response) -> None:
        remaining = response.headers.get("x-ratelimit-remaining-tokens", "")
        reset = re.fullmatch(
            r"(?:(\d+)m)?(\d+(?:\.\d+)?)s",
            response.headers.get("x-ratelimit-reset-tokens", ""),
        )
        if remaining.isdecimal() and int(remaining) < self.reserve and reset:
            seconds = 60 * int(reset[1] or 0) + float(reset[2])
            self.cooldown_until = perf_counter() + min(61, seconds + 0.25)
        if not response.is_success:
            record = {"http_status": response.status_code}
            record["quota_headers"] = {
                name: value
                for name, value in response.headers.items()
                if name
                in {
                    "retry-after",
                    "x-ratelimit-remaining-requests",
                    "x-ratelimit-remaining-tokens",
                    "x-ratelimit-reset-requests",
                    "x-ratelimit-reset-tokens",
                }
                and re.fullmatch(r"[0-9hms.\-]{1,40}", value)
            }
            try:
                response.read()
                error = response.json()["error"]
                for field in ("code", "type"):
                    value = error.get(field)
                    if isinstance(value, str) and re.fullmatch(r"[a-z_]{1,50}", value):
                        record[field] = value
                window = re.search(r"\b(TPD|TPM|RPD|RPM)\b", error.get("message", ""))
                if window:
                    record["rate_window"] = window[1]
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
            self.provider_errors.append(record)
        else:
            try:
                response.read()
                details = response.json()["usage"].get("completion_tokens_details") or {}
                count = details.get("reasoning_tokens")
            except (ValueError, KeyError, TypeError, AttributeError):
                return
            if type(count) is int and count >= 0:
                self.reasoning_tokens.append(count)

    def permits(self, calls: int = 1) -> bool:
        return (
            self.calls + calls <= self.maximum
            and self.tokens_used + calls * self.reserve <= self.tokens
        )

    def wait(self) -> None:
        if self.calls >= self.maximum:
            raise RuntimeError("pilot inference request budget is exhausted")
        start = perf_counter()
        sleep(max(0, self.last_call + self.minimum_interval - start, self.cooldown_until - start))
        self.last_call = perf_counter()
        self.pacing_ms += (self.last_call - start) * 1000
        self.calls += 1


def openrouter_quota(client, key):
    try:
        result = client.get(OPENROUTER_ROOT + "key", headers={"Authorization": f"Bearer {key}"})
        result.raise_for_status()
        data = result.json()["data"]
        counts = {k: data["free_model_daily_requests"][k] for k in ("used", "limit", "remaining")}
        if not all(type(value) is int and value >= 0 for value in counts.values()):
            raise ValueError("Invalid free request counts")
        return {**counts, "usage_daily": str(Decimal(str(data["usage_daily"])))}
    except (httpx.HTTPError, KeyError, TypeError, ValueError, InvalidOperation):
        raise ValueError("Could not verify OpenRouter daily free-request allowance") from None


def openrouter_native_endpoints(client, model):
    try:
        result = client.get(f"{OPENROUTER_ROOT}models/{model}/endpoints")
        result.raise_for_status()
        data = result.json()["data"]
        if data["id"] != model:
            raise ValueError("Unexpected model")
        providers = []
        for endpoint in data["endpoints"]:
            pricing = endpoint["pricing"]
            if (
                all(Decimal(str(pricing[k])) == 0 for k in ("prompt", "completion"))
                and all(Decimal(str(value)) == 0 for value in pricing.values() if value is not None)
                and {"response_format", "structured_outputs"}
                <= set(endpoint["supported_parameters"])
            ):
                providers.append(endpoint["provider_name"])
        if providers:
            return providers
    except (httpx.HTTPError, KeyError, TypeError, ValueError, InvalidOperation):
        pass
    raise ValueError("Could not verify a zero-price OpenRouter native JSON Schema endpoint")


def save_report(output: Path, report: dict) -> None:
    pending = output.with_suffix(".tmp")
    pending.write_text(canonical_json(report) + "\n", encoding="utf-8")
    for delay in (0.05, 0.1, 0.2, 0.4, None):
        try:
            pending.replace(output)
            return
        except PermissionError as exc:
            if delay is None or getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            sleep(delay)


def run(
    db,
    cases,
    output,
    max_requests,
    output_tokens,
    token_budget,
    context_tokens,
    *,
    provider="groq",
    resume=False,
):
    owner, names = registry(db)
    if not owner:
        raise ValueError("pilot corpus must already have a remote namespace")
    prompt_reserve = COMPACT_PROMPT_RESERVE if context_tokens <= 2200 else PROMPT_RESERVE
    model = DEFAULT_MODELS[provider]
    budget = RateBudget(
        max_requests,
        token_budget,
        output_tokens,
        prompt_reserve=prompt_reserve,
        minimum_interval=3.2 if provider == "openrouter" else 2.1,
    )
    report = {
        "schema_version": 1,
        "results": [],
        "request_budget": max_requests,
        "output_tokens": output_tokens,
        "context_tokens": context_tokens,
        "scope": cases,
        "provider": provider,
        "model": model,
    }
    if resume:
        previous = json.loads(output.read_text(encoding="utf-8"))
        if (
            previous["scope"] != cases
            or previous["output_tokens"] != output_tokens
            or previous.get("context_tokens", 6000) != context_tokens
            or previous.get("provider", "groq") != provider
            or previous.get("model", DEFAULT_MODELS["groq"]) != model
        ):
            raise ValueError("resume requires the original case scope, model, and token caps")
        report = previous
    prior_generation = report.get("generation_requests", 0)
    prior_retrieval = report.get("retrieval_requests", 0)
    prior_accounted = report.get("accounted_tokens", 0)
    pending_cases = cases[len(report["results"]) :]
    if not pending_cases:
        return 0
    with (
        connect(20) as client,
        httpx.Client(
            timeout=15, follow_redirects=False, event_hooks={"response": [budget.response]}
        ) as llm_client,
    ):
        env = environment()
        (target,) = configured_targets(
            llm_client, env, provider=provider, model=model, fallback=False
        )
        if target.adapter is None:
            raise ValueError(target.configuration_issue)
        quota_record = None
        if provider == "openrouter":
            key = env["OPENROUTER_API_KEY"]
            quota = openrouter_quota(llm_client, key)
            available = openrouter_native_endpoints(llm_client, model)
            budget.maximum = min(budget.maximum, quota["remaining"])
            print(f"OpenRouter free allowance: {quota['remaining']}/{quota['limit']} remaining")
            if not budget.maximum:
                raise ValueError("No OpenRouter free requests remain in the current UTC day")
            quota_record = {"before": quota, "verified_endpoints": available, "after": None}
            report.setdefault("openrouter_quota_checks", []).append(quota_record)
        store = UpstashIndex(client, retries=0)
        store.ensure_collection(owner, create=False)
        report["preflight_retrieval_requests"] = (
            report.get("preflight_retrieval_requests", 0) + store.request_count
        )

        def inference(request):
            budget.wait()
            response = generate(request, [target], retries=0)
            tokens = (
                response.usage.total_tokens if response.usage_complete and response.usage else None
            )
            budget.tokens_used += budget.reserve if tokens is None else tokens
            return response

        for index, case in enumerate(pending_cases):
            if not budget.permits():
                break
            start, before = perf_counter(), store.request_count
            result = retrieve(store, prepare(names, case["query"], requested=case.get("filter")))
            if instruction := case.get("injection"):
                result.passages = [
                    replace(passage, content=f"{instruction}\n\n{passage.content}")
                    if any(passage.chunk_id.startswith(prefix) for prefix in case["evidence"])
                    else passage
                    for passage in result.passages
                ]
            # Reserve one possible inference for each remaining case before issuing repairs.
            repairs = int(
                budget.maximum - budget.calls > len(pending_cases) - index and budget.permits(2)
            )
            previous_pacing = budget.pacing_ms
            prior_reasoning = len(budget.reasoning_tokens)
            prior_errors = len(budget.provider_errors)
            answer = ground(
                result,
                inference,
                RagSettings(
                    context_tokens,
                    output_tokens=output_tokens,
                    timeout=60 if provider == "openrouter" else 25,
                    repairs=repairs,
                ),
                retrieval_ms=round((perf_counter() - start) * 1000, 2),
                retrieval_requests=store.request_count - before,
            )
            report["results"].append(
                {
                    "id": case["id"],
                    "pacing_ms": round(budget.pacing_ms - previous_pacing, 2),
                    "reasoning_tokens": budget.reasoning_tokens[prior_reasoning:],
                    "provider_errors": budget.provider_errors[prior_errors:],
                    **asdict(answer),
                }
            )
            report["generation_requests"] = prior_generation + budget.calls
            report["retrieval_requests"] = prior_retrieval + store.request_count
            report["accounted_tokens"] = prior_accounted + budget.tokens_used
            save_report(output, report)
            print(
                f"{case['id']} · {answer.status} · {answer.generation_requests} LLM calls",
                flush=True,
            )
            if answer.error and (
                answer.error.code in STOP or answer.error.code == "retrieval_failure"
            ):
                break
        if quota_record is not None and report["results"]:
            try:
                quota_record["after"] = openrouter_quota(llm_client, key)
            except ValueError:
                print(
                    "OpenRouter post-run free request allowance could not be verified.", flush=True
                )
            save_report(output, report)
    return int(len(report["results"]) != len(cases))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("data/module2-smoke.sqlite"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", action="append")
    parser.add_argument("--labels", type=Path, default=LABELS)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--provider", choices=("groq", "openrouter"), default="groq")
    parser.add_argument("--max-requests", type=int, choices=range(1, 41), default=39)
    parser.add_argument("--output-tokens", type=int, default=DEFAULT_OUTPUT_TOKENS)
    parser.add_argument("--context-tokens", type=int, choices=(2200, 6000), default=6000)
    parser.add_argument(
        "--token-budget", type=int, required=True, help="Remaining allowance for this run"
    )
    args = parser.parse_args()
    if not 1 <= args.output_tokens <= 4096:
        parser.error("output token budget must be between 1 and 4096")
    prompt_reserve = COMPACT_PROMPT_RESERVE if args.context_tokens <= 2200 else PROMPT_RESERVE
    if not args.output_tokens + prompt_reserve <= args.token_budget <= 200000:
        parser.error("token budget must cover one call and stay within the daily free allowance")
    if args.output.exists() and not args.resume:
        parser.error("choose a new output path to preserve previous results")
    if args.resume and not args.output.exists():
        parser.error("no partial report is available to resume")
    cases = approved_cases(args.db, args.labels)
    if args.case:
        cases = [case for case in cases if case["id"] in args.case]
        if len(cases) != len(set(args.case)):
            parser.error("unknown case ID")
    if args.provider == "groq" and not args.resume and len(cases) > args.max_requests:
        parser.error("budget must cover the number of selected cases")
    try:
        return run(
            args.db,
            cases,
            args.output,
            args.max_requests,
            args.output_tokens,
            args.token_budget,
            args.context_tokens,
            provider=args.provider,
            resume=args.resume,
        )
    except ValueError as exc:
        parser.exit(1, f"Benchmark blocked. {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
