"""Run bounded live Groq integration through the local FastAPI application."""

import argparse
import os
import re
import socket
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch

import httpx
import uvicorn
from dotenv import dotenv_values

from evaluation.run_llm import QUOTA_HEADERS
from evaluation.run_rag import RateBudget, save_report
from herbie import api_service
from herbie.api import create_app
from herbie.api_models import ApiSettings
from herbie.llm import LLMError
from herbie.llm_providers import GroqProvider

MODEL = "openai/gpt-oss-120b"
STOP = {"authentication", "billing", "rate_limit", "timeout"}
CHECKS = (
    (
        "comic-origin",
        "What enchanted hammer does Thor carry in Marvel Comics?",
        "main",
        "supported",
        ("mjolnir",),
        "marvel_comics",
    ),
    ("pronoun", "Who is his father?", "main", "supported", ("odin",), "marvel_comics"),
    (
        "mcu-switch",
        "Who portrays Thor in the MCU and in what film did that portrayal begin?",
        "main",
        "supported",
        ("chris hemsworth", "thor (2011)"),
        "mcu",
    ),
    ("isolated-pronoun", "Who is his father?", "isolated", "clarification_needed", (), None),
    (
        "ambiguous-intent",
        "What year did Secret Wars come out? Give a single date and don't assume "
        "which series I mean.",
        None,
        "ambiguous",
        (),
        None,
    ),
    (
        "compound",
        "Who portrays Wanda Maximoff in the MCU, and who portrays Tony Stark in the MCU?",
        None,
        "supported",
        ("elizabeth olsen", "robert downey"),
        "mcu",
    ),
    (
        "unsupported",
        "What exact serial number is engraved on Tony Stark's original Marvel Comics armor?",
        None,
        "insufficient",
        (),
        "marvel_comics",
    ),
)


def run(output, tokens):
    key = dotenv_values(".env", interpolate=False).get("GROQ_GPT_OSS_120B_API_KEY")
    if not key:
        raise ValueError("Benchmark-only Groq key is missing")
    env = {
        "GROQ_API_KEY": key,
        "HERBIE_LLM_PROVIDER": "groq",
        "HERBIE_GROQ_MODEL": MODEL,
        "HERBIE_LLM_FREE_TARGETS": f"groq:{MODEL}",
        "HERBIE_LLM_FALLBACK": "false",
    }
    budget = RateBudget(11, tokens, 2048, minimum_interval=2.2)
    provider_calls = []
    agent_runs = []
    stopped = None
    original_generate = GroqProvider.generate
    original_answer = api_service.cloud_answer

    def observed_generate(provider, model, request):
        nonlocal stopped
        if stopped or not budget.permits():
            raise LLMError("rate_limit", "Live integration budget closed", sent=False)
        budget.wait()
        counters = {}
        details = {}
        reason_before = len(budget.reasoning_tokens)

        def observe(response):
            budget.response(response)
            counters.update(
                {
                    name: value
                    for name, value in response.headers.items()
                    if name in QUOTA_HEADERS and re.fullmatch(r"[0-9hms.\-]{1,40}", value)
                }
            )
            details["http_status"] = response.status_code
            if not response.is_success:
                try:
                    response.read()
                    failure = response.json()["error"]
                    for key in ("code", "type"):
                        value = failure.get(key)
                        if isinstance(value, str) and re.fullmatch(r"[a-z_]{1,50}", value):
                            details[key] = value
                except (KeyError, TypeError, AttributeError, ValueError):
                    pass

        hooks = provider.client.event_hooks["response"]
        hooks.append(observe)
        started = monotonic()
        error = usage = None
        try:
            result = original_generate(provider, model, request)
            usage = result.usage
            return result
        except LLMError as exc:
            error, usage = exc.info, exc.usage
            if error.code in STOP:
                stopped = error.code
            raise
        finally:
            hooks.remove(observe)
            total = usage.total_tokens if usage else None
            budget.tokens_used += budget.reserve if total is None else total
            provider_calls.append(
                {
                    "usage": asdict(usage) if usage else None,
                    "error": asdict(error) if error else None,
                    "rate_limits": counters,
                    "provider_response": details,
                    "reasoning_tokens": next(iter(budget.reasoning_tokens[reason_before:]), None),
                    "latency_ms": round((monotonic() - started) * 1000, 2),
                }
            )

    def observed_answer(*args, **kwargs):
        result = original_answer(*args, **kwargs)
        agent_runs.append(asdict(result))
        return result

    with (
        TemporaryDirectory(prefix="herbie-module11-") as directory,
        socket.socket() as listener,
        patch.dict(os.environ, env),
        patch.object(GroqProvider, "generate", observed_generate),
        patch.object(api_service, "cloud_answer", observed_answer),
    ):
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        settings = ApiSettings(
            knowledge_db=Path("data/module2-smoke.sqlite"),
            conversation_db=Path(directory, "integration.sqlite"),
            request_timeout=180,
        )
        server = uvicorn.Server(
            uvicorn.Config(create_app(settings), log_level="warning", access_log=False)
        )
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            until = monotonic() + 10
            while not server.started and worker.is_alive() and monotonic() < until:
                sleep(0.05)
            if not server.started:
                raise ValueError("Local API server did not start")
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=185, trust_env=False
            ) as client:
                return exercise(client, output, provider_calls, agent_runs, budget, lambda: stopped)
        finally:
            server.should_exit = True
            worker.join(timeout=10)


def exercise(client, output, provider_calls, agent_runs, budget, stop):
    health, ready = client.get("/health"), client.get("/ready")
    report = {
        "schema_version": 1,
        "provider": "groq",
        "model": MODEL,
        "health": health.status_code,
        "readiness": {"http_status": ready.status_code, **ready.json()},
        "cases": [],
    }
    save_report(output, report)
    if health.status_code != 200 or ready.status_code != 200:
        return 1
    ids = {role: client.post("/api/v1/conversations").json()["id"] for role in ("main", "isolated")}
    for ident, question, role, status, words, continuum in CHECKS:
        if stop():
            break
        payload = {"message": question}
        if role:
            payload["conversation_id"] = ids[role]
        before_calls, before_runs = len(provider_calls), len(agent_runs)
        started = monotonic()
        response = client.post("/api/v1/chat", json=payload)
        body = response.json()
        row = {
            "id": ident,
            "http_status": response.status_code,
            "latency_ms": round((monotonic() - started) * 1000, 2),
            "body": body,
            "provider_calls": provider_calls[before_calls:],
            "agent": agent_runs[before_runs:],
            "failures": [],
        }
        errors = row["failures"]
        actual_status = body.get("status")
        if response.status_code != 200 or (
            actual_status != status
            and not (status == "ambiguous" and actual_status == "clarification_needed")
        ):
            errors.append("unexpected status")
        if words and not all(word in body.get("answer", "").casefold() for word in words):
            errors.append("expected answer components absent")
        if continuum:
            continuity = body.get("continuity") or {}
            if continuum not in (continuity.get("explicit_filter"), *continuity.get("media", [])):
                errors.append("expected continuity absent")
        citations = {c["id"]: c for c in body.get("citations", [])}
        if words and (
            not citations
            or any(
                not claim["refs"] or not set(claim["refs"]) <= citations.keys()
                for claim in body.get("claims", [])
            )
        ):
            errors.append("missing or inconsistent citation metadata")
        if ident == "isolated-pronoun" and (row["provider_calls"] or row["agent"]):
            errors.append("isolated clarification reached the agent or provider")
        if any(
            len(entry["searches"]) > 3 or entry["rag"]["generation_requests"] > 3
            for entry in row["agent"]
        ):
            errors.append("agent exceeded its execution bounds")
        if ident == "compound" and not any(len(entry["parts"]) >= 2 for entry in row["agent"]):
            errors.append("compound question was not decomposed")
        report["cases"].append(row)
        report.update(
            accounted_tokens=budget.tokens_used, generation_requests=budget.calls, stop=stop()
        )
        save_report(output, report)
        print(
            f"{ident} {response.status_code} {actual_status} calls={len(row['provider_calls'])}",
            flush=True,
        )
    for role, ident in ids.items():
        endpoint = f"/api/v1/conversations/{ident}"
        transcript = client.get(endpoint).json().get("messages", [])
        expected = [
            row["body"]
            for row in report["cases"]
            if row["body"].get("conversation_id") == ident and row["http_status"] == 200
        ]
        archived = {
            message["id"]: message for message in transcript if message["role"] == "assistant"
        }
        consistent = len(transcript) == 2 * len(expected) and all(
            (stored := archived.get(reply["assistant_message_id"]))
            and stored["response"]["citations"] == reply["citations"]
            and stored["response"]["status"] == reply["status"]
            for reply in expected
        )
        deleted = (
            client.delete(endpoint).status_code == 204 and client.get(endpoint).status_code == 404
        )
        report.setdefault("lifecycle", {})[role] = {
            "turns": len(expected),
            "restored": consistent,
            "deleted": deleted,
        }
    save_report(output, report)
    return int(
        len(report["cases"]) != len(CHECKS)
        or any(row["failures"] for row in report["cases"])
        or not all(row["restored"] and row["deleted"] for row in report["lifecycle"].values())
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--token-budget", type=int, choices=range(10_000, 45_001), metavar="N", required=True
    )
    args = parser.parse_args()
    if args.output.exists() or args.output.with_suffix(".tmp").exists():
        parser.error("Use a fresh output path")
    return run(args.output, args.token_budget)


if __name__ == "__main__":
    raise SystemExit(main())
