"""Bounded, opt-in qualification of direct GPT-OSS 120B V2 routes."""

import argparse
import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx
from fastapi.testclient import TestClient

from evaluation.qualify_cloudflare import INPUT_NEURONS, OUTPUT_NEURONS, usage_metadata
from herbie.api import create_app
from herbie.api_models import ApiSettings
from herbie.api_service import ApiService
from herbie.conversation_markdown import parse_answer
from herbie.llm import GenerationRequest, LLMError, Message, generate
from herbie.llm_config import configured_targets, environment
from herbie.local_api import configure_local
from herbie.provider_registry import (
    ROUTES,
    Evidence,
    credential_fingerprint,
    evidence_path,
    qualification,
    v2_environment,
)

DIRECT = ("cloudflare", "groq", "sambanova")
MODELS = {
    "groq": "https://api.groq.com/openai/v1/models",
    "sambanova": "https://api.sambanova.ai/v1/models",
    "inferbase": "https://api.inferbase.ai/api/v1/inference/models",
    "ovhcloud": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/models",
}
QUESTIONS = ("Tell me about Doctor Doom.", "Why does he hate Reed Richards?")
MAX_ATTEMPTS = 6


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def discover(provider, env):
    route = ROUTES[provider]
    evidence = Evidence(
        model=route.model, credential_fingerprint=credential_fingerprint(env, provider)
    )
    if provider not in MODELS:
        return evidence, {"http_status": None}
    candidate = v2_environment(env, provider)
    key = candidate.get(route.keys[0], "")
    if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        return evidence, {"http_status": None}
    try:
        with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client:
            response = client.get(MODELS[provider], headers={"Authorization": f"Bearer {key}"})
            if response.status_code in (401, 403):
                evidence.authenticated = False
                evidence.failure = "authentication"
            details = {"http_status": response.status_code}
            if response.is_success:
                models = response.json().get("data", [])
                match = next((row for row in models if row.get("id") == route.model), None)
                evidence.model_available = match is not None
                if provider in DIRECT:
                    evidence.authenticated = True
                if match:
                    details["limits"] = {
                        name: match[name]
                        for name in ("context_window", "max_completion_tokens", "max_output_tokens")
                        if type(match.get(name)) is int
                    }
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        return evidence, {"http_status": None}
    return evidence, details


class Meter:
    def __init__(self, provider: str, tokens: int, neurons: int):
        self.provider = provider
        self.tokens_left = min(tokens, 12_000)
        self.neurons_left = Decimal(min(neurons, 500))
        self.calls: list[dict] = []
        self.reason: str | None = None

    def reserve(self, request):
        body = json.loads(request.content)
        output = body.get("max_completion_tokens", body.get("max_tokens"))
        upper_input = len(request.content) + 256
        if self.provider == "cloudflare":
            reserve = upper_input * INPUT_NEURONS + output * OUTPUT_NEURONS
            affordable = reserve <= self.neurons_left
        else:
            affordable = upper_input + output <= self.tokens_left
        if self.reason or len(self.calls) >= MAX_ATTEMPTS or not affordable:
            self.reason = self.reason or "qualification_budget"
            raise LLMError("configuration", "Qualification allowance was reserved", sent=False)
        self.calls.append({"cap": output, "started": perf_counter()})

    def observe(self, response):
        call = self.calls[-1]
        call["latency_ms"] = round((perf_counter() - call.pop("started")) * 1000, 2)
        facts = usage_metadata(response)
        call.update(facts)
        if not response.is_success:
            self.reason = f"http_{response.status_code}"
            return
        try:
            usage = response.json().get("usage", {})
        except ValueError:
            self.reason = "missing_usage"
            return
        call["usage"] = {
            key: usage[key]
            for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            if type(usage.get(key)) is int and usage[key] >= 0
        }
        if self.provider == "cloudflare":
            neurons = facts.get("neurons")
            if neurons is None:
                self.reason = "missing_neuron_usage"
            else:
                self.neurons_left -= Decimal(neurons)
        elif "total_tokens" in call["usage"]:
            self.tokens_left -= call["usage"]["total_tokens"]
        else:
            self.reason = "missing_token_usage"
        # Groq's token counters may constrain the current minute independently of the trial.
        remaining = facts.get("quota_headers", {}).get("x-ratelimit-remaining-tokens")
        if self.provider == "groq" and remaining is not None and remaining.isdecimal():
            if int(remaining) == 0:
                self.reason = "provider_token_window_exhausted"


def run(provider, env, evidence, meter):
    route = ROUTES[provider]
    env = v2_environment(env, provider)
    env["HERBIE_LLM_FREE_TARGETS"] = f"{provider}:{route.model}"

    def target(client):
        client.event_hooks["request"].append(meter.reserve)
        client.event_hooks["response"].append(meter.observe)
        return configured_targets(
            client, env, provider=provider, model=route.model, fallback=False
        )[0]

    class QualificationService(ApiService):
        @staticmethod
        def model_target(client, _env, selected):
            if selected != provider:
                raise ValueError("Qualification uses one provider")
            return target(client)

    report = {"model": route.model, "turns": [], "calls": meter.calls}
    with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
        result = generate(
            GenerationRequest(
                (Message("user", "In one sentence, greet a Marvel reader."),),
                max_output_tokens=256,
                reasoning_effort="low",
            ),
            (target(client),),
            retries=0,
        )
    segments, _ = (
        parse_answer(result.content, {}, None, lambda *_args, **_details: None, direct=True)
        if isinstance(result.content, str)
        else ([], [])
    )
    report["minimal"] = {
        "status": result.status,
        "text": "\n\n".join(item.text for item in segments),
        "usage": asdict(result.usage) if result.usage else None,
    }
    if result.status != "ok" or meter.reason or not segments:
        report["stopped"] = meter.reason or (
            result.error.code if result.error else "no_usable_text"
        )
        return report
    evidence.compose = True
    evidence.authenticated = True
    evidence.model_available = True

    configure_local()
    with TemporaryDirectory(prefix="herbie-v2-provider-") as root:
        settings = ApiSettings.from_environment().model_copy(
            update={"engine": "v2", "conversation_db": Path(root) / "chat.sqlite"},
        )
        with TestClient(create_app(service=QualificationService(settings))) as app:
            thread = app.post("/api/v1/conversations").json()["id"]
            for message in ("Hello!", *QUESTIONS):
                if meter.reason:
                    break
                start = perf_counter()
                response = app.post(
                    "/api/v1/chat",
                    json={
                        "provider": provider,
                        "conversation_id": thread,
                        "message": message,
                    },
                )
                payload = response.json()
                details = payload.get("v2") or {}
                report["turns"].append(
                    {
                        "message": message,
                        "http": response.status_code,
                        "elapsed_ms": round((perf_counter() - start) * 1000, 2),
                        "answer": payload.get("answer"),
                        "status": payload.get("status"),
                        "coverage": details.get("coverage"),
                        "incomplete": details.get("incomplete"),
                        "citations": payload.get("citations"),
                        "call_count": details.get("inference_calls"),
                        "error": payload.get("error"),
                    }
                )
                if not response.is_success:
                    break
            saved = app.get(f"/api/v1/conversations/{thread}").json()["messages"]
        log = settings.conversation_db.with_suffix(".v2-diagnostics.jsonl")
        traces = (
            [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            if log.exists()
            else []
        )
        report["diagnostics"] = traces
        report["persisted_messages"] = len(saved)
        decisions = [r for r in traces if r["phase"] == "decide" and r["outcome"] == "ok"]
        evidence.decide = bool(decisions) and decisions[0].get("schema_validation") == "valid"
        completed = [r for r in traces if r["phase"] == "compose" and r["outcome"] == "ok"]
        evidence.conversation = (
            len(saved) == 6
            and len(decisions) == 3
            and len(completed) >= 2
            and all(turn.get("answer") and not turn.get("incomplete") for turn in report["turns"])
        )
        if meter.calls:
            evidence.latency_ms = meter.calls[-1].get("latency_ms")
    report["stopped"] = meter.reason
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=tuple(ROUTES))
    parser.add_argument("--discover", action="store_true")
    parser.add_argument(
        "--confirm-free",
        action="store_true",
        help="Attest the exact account and route are free with no paid overflow",
    )
    parser.add_argument("--remaining-requests", type=int, default=0)
    parser.add_argument("--remaining-tokens", type=int, default=0)
    parser.add_argument("--remaining-neurons", type=int, default=0)
    args = parser.parse_args(argv)
    env = environment()
    evidence, discovery = discover(args.provider, env)
    path = evidence_path(env)
    existing = {p: e.model_dump() for p in ROUTES if (e := qualification(env, p)) is not None}
    if args.discover:
        old = existing.get(args.provider, {})
        if old and evidence.authenticated is not False:
            for key in ("free_confirmed", "decide", "compose", "conversation", "latency_ms"):
                setattr(evidence, key, old.get(key))
        existing[args.provider] = evidence.model_dump()
        save(path, existing)
        print(
            json.dumps(
                {
                    "provider": args.provider,
                    **discovery,
                    **evidence.model_dump(exclude={"credential_fingerprint"}),
                }
            )
        )
        return 0
    if args.provider not in DIRECT or not args.confirm_free:
        parser.error("Only an attested zero-cost direct route may run inference")
    if args.provider == "cloudflare":
        if args.remaining_neurons < 500:
            parser.error("The Cloudflare qualification reserves 500 free neurons")
    elif (
        not evidence.authenticated
        or not evidence.model_available
        or args.remaining_requests < 6
        or args.remaining_tokens < 12_000
    ):
        parser.error("Verify the exact model and at least 6 free requests and 12,000 tokens")
    evidence.free_confirmed = True
    meter = Meter(args.provider, args.remaining_tokens, args.remaining_neurons)
    report = run(args.provider, env, evidence, meter)
    save(path.parent / f"v2-qualification-{args.provider}.json", report)
    print(
        json.dumps(
            {
                "provider": args.provider,
                **evidence.model_dump(exclude={"credential_fingerprint"}),
                **report,
            },
            ensure_ascii=True,
        )
    )
    # Publish a completed operational trial only. Semantic comparison still requires review.
    existing[args.provider] = evidence.model_dump()
    save(path, existing)
    return 0 if evidence.qualified else 1


if __name__ == "__main__":
    raise SystemExit(main())
