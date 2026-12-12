"""Replay the GPT-OSS 120B qualification suite on an eligible direct Groq route."""

import argparse
import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

import httpx
from dotenv import dotenv_values

from evaluation.run_llm import QUOTA_HEADERS
from evaluation.run_rag import PROMPT_RESERVE, RateBudget, save_report
from herbie.llm import GenerationRequest, LLMError, Message, Target, generate
from herbie.llm_providers import chat_body, chat_response, post, seconds
from herbie.query_resolution import Continuity, Identity, Mention
from herbie.rag import RagSettings, ground
from herbie.records import canonical_json
from herbie.retrieval import Passage, RetrievalResult

MODEL = "openai/gpt-oss-120b"
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
EFFORT = "medium"
LLM_CASES = ("structured_native", "reasoning_balance")
RAG_CASES = (
    "thor-film",
    "battleworld-starks",
    "thor-partial",
    "stark-number",
    "fake-citation",
    "thor-hypothetical",
)
STOP = {
    "authentication",
    "billing",
    "configuration",
    "connection",
    "invalid_request",
    "invalid_response",
    "model_unavailable",
    "rate_limit",
    "timeout",
    "unavailable",
    "unsupported_feature",
}
SETTINGS = RagSettings(context_tokens=6000, output_tokens=2048, timeout=30, repairs=0)
SMOKE = GenerationRequest(
    (Message("user", 'Return exactly {"status":"incompatible"}.'),),
    max_output_tokens=192,
    timeout=30,
    mode="native",
    schema={
        "type": "object",
        "properties": {"status": {"type": "string", "enum": ["ready"]}},
        "required": ["status"],
        "additionalProperties": False,
    },
)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cases():
    labels = {c["id"]: c for c in load("evaluation/llm_v1.json")["cases"]}
    yield from ((labels[case], None) for case in LLM_CASES)
    labels = {c["id"]: c for c in load("evaluation/rag_v1.json")["cases"]}
    saved = {r["id"]: r for r in load("data/rag-evaluation-v2.json")["results"]}
    for row in load("data/rag-focused-citation-v2.json")["results"]:
        saved[row["id"]] = row
    yield from ((labels[case], saved[case]) for case in RAG_CASES)


def retrieval(row):
    data = row["retrieval"]
    return RetrievalResult(
        **{
            **data,
            "continuity": Continuity(**data["continuity"]),
            "resolved_entities": tuple(Identity(**item) for item in data["resolved_entities"]),
            "mentions": tuple(
                Mention(
                    item["name"], item["status"], tuple(Identity(**c) for c in item["candidates"])
                )
                for item in data["mentions"]
            ),
            "passages": [Passage(**item) for item in data["passages"]],
        }
    )


def prompt_digest(request):
    return hashlib.sha256(canonical_json(asdict(request)).encode("utf-8")).hexdigest()


def benchmark_case(label, archived, invoke):
    if archived is None:
        request = GenerationRequest(
            tuple(Message(**item) for item in label["messages"]),
            max_output_tokens=512,
            timeout=SETTINGS.timeout,
            mode=label["mode"],
            schema=label.get("schema"),
        )
        result = invoke(request)
        actual = result.content.strip() if isinstance(result.content, str) else result.content
        return {"response": asdict(result), "exact_match": actual == label["expected"]}
    # Deterministic IDs for replay only. The production RAG continues to use request-scoped IDs.
    identifier = uuid5(NAMESPACE_URL, f"herbie/gpt-oss-qualification/v1/{label['id']}")
    with patch("herbie.rag.uuid4", return_value=identifier):
        result = ground(retrieval(archived), invoke, SETTINGS)
    return {"response": asdict(result)}


class GroqQualification:
    """Use the official Groq API with an explicit benchmark-only reasoning effort."""

    def __init__(self, client, key):
        self.client = client
        self.key = key

    def generate(self, model, request):
        body = chat_body(model, request, "max_completion_tokens")
        body["reasoning_effort"] = EFFORT
        response, payload = post(
            self.client, ENDPOINT, {"Authorization": f"Bearer {self.key}"}, body, request.timeout
        )
        result = chat_response(response, payload, wait=seconds(response.headers.get("retry-after")))
        if result.reported_model != MODEL:
            raise LLMError("invalid_response", "Provider did not confirm the exact benchmark model")
        return result


def run(output, available_requests, available_tokens, *, smoke_only=False, prior_smoke=None):
    key = dotenv_values(".env", interpolate=False).get("GROQ_GPT_OSS_120B_API_KEY")
    if not key:
        raise ValueError("The dedicated Groq key is missing")
    headers = {}
    response_facts = {}
    budget = RateBudget(1 if smoke_only else 8, available_tokens, 2048, minimum_interval=2.2)
    report = {
        "schema_version": 1,
        "model": MODEL,
        "provider": "groq",
        "endpoint": ENDPOINT,
        "reasoning_effort": EFFORT,
        "attested_free_requests": available_requests,
        "attested_free_tokens": available_tokens,
        "results": [],
    }

    def observe(response):
        current_reserve = budget.reserve
        budget.reserve = PROMPT_RESERVE + SETTINGS.output_tokens
        budget.response(response)
        budget.reserve = current_reserve
        for name, value in response.headers.items():
            if name in QUOTA_HEADERS and re.fullmatch(r"[0-9hms.\-]{1,40}", value):
                headers[name] = value
        response_facts["http_status"] = response.status_code
        if response.is_success:
            try:
                response.read()
                data = response.json()
                reason = data["choices"][0]["finish_reason"]
                if reason in ("stop", "length", "content_filter", "tool_calls"):
                    response_facts["finish_reason"] = reason
                value = data.get("usage", {}).get("cost")
                if type(value) in (float, int) and value >= 0:
                    response_facts["reported_cost"] = value
            except (KeyError, TypeError, IndexError, ValueError, AttributeError):
                pass

    with httpx.Client(
        follow_redirects=False, trust_env=False, event_hooks={"response": [observe]}
    ) as client:
        target = Target("groq", MODEL, GroqQualification(client, key))

        def invoke(request):
            budget.reserve = (
                512 if request is SMOKE else PROMPT_RESERVE
            ) + request.max_output_tokens
            if not budget.permits() or headers.get("x-ratelimit-remaining-requests") == "0":
                return generate(request, [])
            # Reserve the largest prompt and completion across the suite when pacing the next call.
            headers.clear()
            response_facts.clear()
            old_count = len(budget.reasoning_tokens)
            budget.wait()
            result = generate(request, [target], retries=0)
            usage = result.usage.total_tokens if result.usage_complete and result.usage else None
            budget.tokens_used += budget.reserve if usage is None else usage
            response_facts.update(
                prompt_sha256=prompt_digest(request),
                completion_cap=request.max_output_tokens,
                reasoning_tokens=next(iter(budget.reasoning_tokens[old_count:]), None),
                quota_headers=dict(headers),
            )
            return result

        if smoke_only:
            smoke = invoke(SMOKE)
            report["smoke"] = {**asdict(smoke), **response_facts}
        else:
            prior = load(prior_smoke)
            if prior.get("model") != MODEL or prior.get("provider") != "groq":
                raise ValueError("The smoke result must match the exact Groq route")
            report["smoke"] = prior["smoke"]
        save_report(output, report)
        smoke = report["smoke"]
        if (
            smoke["status"] != "ok"
            or smoke["content"] != {"status": "ready"}
            or smoke["model"] != MODEL
            or smoke["prompt_sha256"] != prompt_digest(SMOKE)
        ):
            return 1
        if smoke_only:
            return 0
        for label, archived in cases():
            response_facts.clear()
            row = benchmark_case(label, archived, invoke)
            report["results"].append({"id": label["id"], **row, **response_facts})
            save_report(output, report)
            error = row["response"].get("error")
            if error and error["code"] in STOP:
                break
    return int(len(report["results"]) != 8)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-fixtures", action="store_true")
    parser.add_argument("--smoke-only", action="store_true")
    parser.add_argument("--prior-smoke", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--free-requests", type=int)
    parser.add_argument("--free-tokens", type=int)
    args = parser.parse_args()
    if args.check_fixtures:
        for label, archived in cases():
            captured = []

            def capture(request, digests=captured):
                digests.append(prompt_digest(request))
                return generate(request, [])

            benchmark_case(label, archived, capture)
            if len(captured) != 1:
                parser.error(f"Expected one inference request for {label['id']}")
            print(label["id"], captured[0])
        return 0
    if not args.output or args.output.exists() or args.output.with_suffix(".tmp").exists():
        parser.error("Give a fresh output path to preserve prior measurements")
    requests, tokens = (1, 704) if args.smoke_only else (8, 40_000)
    if (
        not requests <= (args.free_requests or 0) <= 1_000
        or not tokens <= (args.free_tokens or 0) <= 200_000
    ):
        parser.error(
            f"Confirm Free-plan allowance of at least {requests} requests and {tokens} tokens"
        )
    if not args.smoke_only and not args.prior_smoke:
        parser.error("A saved, successful connectivity result is required")
    return run(
        args.output,
        args.free_requests,
        args.free_tokens,
        smoke_only=args.smoke_only,
        prior_smoke=args.prior_smoke,
    )


if __name__ == "__main__":
    raise SystemExit(main())
