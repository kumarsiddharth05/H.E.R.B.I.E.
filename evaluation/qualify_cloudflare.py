"""Run the existing eight-case qualification on direct Cloudflare Workers AI."""

import argparse
import re
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter

import httpx
from dotenv import dotenv_values

from evaluation.qualify_gpt_oss import EFFORT, STOP, benchmark_case, cases, prompt_digest
from evaluation.run_llm import QUOTA_HEADERS
from evaluation.run_rag import save_report
from herbie.llm import Target, generate, messages_with_schema
from herbie.llm_providers import CLOUDFLARE_GPT_OSS, CloudflareProvider, dictionary, token_count
from herbie.records import canonical_json

INPUT_NEURONS = Decimal("0.031818")
OUTPUT_NEURONS = Decimal("0.068182")
NEURON_BUDGET = Decimal(2000)
DAILY_FREE_NEURONS = Decimal(10000)


def decimal_or_none(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and number >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def usage_metadata(response):
    facts = {
        "http_status": response.status_code,
        "quota_headers": {
            k: v
            for k, v in response.headers.items()
            if k in QUOTA_HEADERS and re.fullmatch(r"[0-9hms.\-]{1,40}", v)
        },
    }
    try:
        response.read()
        data = dictionary(response.json())
    except (ValueError, RecursionError):
        return facts
    usage = dictionary(data.get("usage"))
    for value, origin in (
        (usage.get("neurons"), "usage.neurons"),
        (response.headers.get("cf-ai-neurons"), "cf-ai-neurons"),
    ):
        if (number := decimal_or_none(value)) is not None:
            facts.update(neurons=str(number), neurons_source=origin)
            break
    choices = data.get("choices")
    first = dictionary(choices[0]) if isinstance(choices, list) and choices else {}
    finish = first.get("finish_reason")
    facts["finish_reason"] = finish if finish in ("stop", "length", "content_filter") else None
    details = dictionary(usage.get("completion_tokens_details"))
    facts["reasoning_tokens"] = token_count(details.get("reasoning_tokens"))
    if (cost := decimal_or_none(usage.get("cost"))) is not None:
        facts["reported_cost"] = str(cost)
    return facts


def run(output, available, *, case=None):
    env = dotenv_values(".env", interpolate=False)
    account = env.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = env.get("CLOUDFLARE_API_TOKEN", "").strip()
    if env.get("CLOUDFLARE_LLM_MODEL") != CLOUDFLARE_GPT_OSS:
        raise ValueError("Configure the exact Workers AI GPT-OSS 120B model")
    if (
        not token
        or not token.isascii()
        or not token.isprintable()
        or any(c.isspace() for c in token)
    ):
        raise ValueError("CLOUDFLARE_API_TOKEN is missing or invalid")
    facts = {}
    accounted = Decimal(0)
    provider_reported = Decimal(0)
    attempts = 0
    limit = 1 if case else 8
    neuron_budget = Decimal(500) if case else NEURON_BUDGET
    report = {
        "schema_version": 1,
        "model": CLOUDFLARE_GPT_OSS,
        "provider": "cloudflare",
        "endpoint": "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions",
        "reasoning_effort": EFFORT,
        "reasoning_parameter": "Workers AI model default",
        "attested_free_neurons": str(available),
        "neuron_budget": str(neuron_budget),
        "results": [],
    }

    def observe(response):
        facts.update(usage_metadata(response))

    with httpx.Client(
        follow_redirects=False, trust_env=False, event_hooks={"response": [observe]}
    ) as client:
        target = Target(
            "cloudflare", CLOUDFLARE_GPT_OSS, CloudflareProvider(client, token, account)
        )

        def invoke(request):
            nonlocal accounted, provider_reported, attempts
            # Serialized UTF-8 bytes bound text tokens conservatively and allow template headroom.
            prompt_bytes = len(
                canonical_json(
                    {
                        "messages": [asdict(message) for message in messages_with_schema(request)],
                        "schema": request.schema,
                    }
                ).encode("utf-8")
            )
            reserve = (
                prompt_bytes + 1024
            ) * INPUT_NEURONS + request.max_output_tokens * OUTPUT_NEURONS
            if attempts >= limit or accounted + reserve > min(available, neuron_budget):
                return generate(request, ())
            attempts += 1
            result = generate(request, (target,), retries=0)
            if case and isinstance(result.content, dict):
                # Preserve only the locally schema-validated draft on this diagnostic path.
                facts["generation_draft"] = result.content
            neurons = decimal_or_none(facts.get("neurons"))
            if neurons is not None:
                provider_reported += neurons
            else:
                usage = result.usage
                if usage and usage.input_tokens is not None and usage.output_tokens is not None:
                    neurons = (
                        usage.input_tokens * INPUT_NEURONS + usage.output_tokens * OUTPUT_NEURONS
                    )
                    facts.update(neurons=str(neurons), neurons_source="published token conversion")
            accounted += reserve if neurons is None else neurons
            facts.update(
                prompt_sha256=prompt_digest(request),
                completion_cap=request.max_output_tokens,
                accounted_neurons=str(accounted),
            )
            return result

        for label, archived in cases():
            if case and label["id"] != case:
                continue
            facts.clear()
            started = perf_counter()
            row = benchmark_case(label, archived, invoke)
            elapsed = round((perf_counter() - started) * 1000, 2)
            report["results"].append({"id": label["id"], **row, "elapsed_ms": elapsed, **facts})
            report.update(
                requests=attempts,
                accounted_neurons=str(accounted),
                provider_reported_neurons=str(provider_reported),
            )
            save_report(output, report)
            error = row["response"].get("error")
            if error and error["code"] in STOP:
                break
    return int(attempts != limit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=("thor-hypothetical",))
    parser.add_argument(
        "--free-neurons", required=True, help="Verified free neuron balance for today"
    )
    args = parser.parse_args()
    available = decimal_or_none(args.free_neurons)
    required = 500 if args.case else NEURON_BUDGET
    if available is None or not required <= available <= DAILY_FREE_NEURONS:
        parser.error(f"Confirm at least {required} neurons of today's free allocation")
    if args.output.exists() or args.output.with_suffix(".tmp").exists():
        parser.error("Use a fresh output path to preserve earlier benchmarks")
    try:
        return run(args.output, available, case=args.case)
    except ValueError:
        parser.exit(1, "Cloudflare qualification configuration or fixtures are invalid.\n")


if __name__ == "__main__":
    raise SystemExit(main())
