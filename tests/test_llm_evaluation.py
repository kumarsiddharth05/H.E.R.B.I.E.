import json
import sys

import httpx
import pytest

from evaluation import run_llm
from evaluation.run_llm import recommendation


def report(provider, *, latency, native=True, shared_status="ok"):
    return {
        "provider": provider,
        "model": f"{provider}-configured-model",
        "cases": [
            {
                "case_id": "common",
                "attempts": [{"requested": True}],
                "status": shared_status,
                "pass": shared_status == "ok",
                "latency_ms": latency,
            },
            {"case_id": "structured_native", "pass": native},
        ],
    }


def test_default_requires_comparable_measurements_and_native_validation():
    first = report("groq", latency=100)
    assert recommendation([first], {"common"}) is None
    assert (
        recommendation([first, report("gemini", latency=50, shared_status="failed")], {"common"})
        is None
    )
    assert recommendation([first, report("gemini", latency=100)], {"common"}) is None
    assert recommendation(
        [first, report("gemini", latency=50), report("nvidia", latency=10, native=False)],
        {"common"},
    ) == {
        "provider": "gemini",
        "model": "gemini-configured-model",
        "shared_latency_p50_ms": 50,
    }


def test_missing_remaining_provider_prevents_recommendation():
    first, second = report("gemini", latency=50), report("openrouter", latency=100)
    required = {
        ("gemini", first["model"]),
        ("openrouter", second["model"]),
        ("groq", "other"),
    }
    assert recommendation([first, second], {"common"}, required_targets=required) is None


def test_smoke_respects_the_request_budget(monkeypatch, capsys):
    real_client = httpx.Client
    calls = []

    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "LANTERN"}, "finish_reason": "stop"}],
            },
        )

    monkeypatch.setattr(
        run_llm.httpx,
        "Client",
        lambda **kwargs: real_client(**kwargs, transport=httpx.MockTransport(handler)),
    )
    free = ",".join(
        f"{provider}:{model}" for provider, model in run_llm.PILOT if provider == "openrouter"
    )
    monkeypatch.setattr(
        run_llm,
        "environment",
        lambda: {"OPENROUTER_API_KEY": "test-placeholder", "HERBIE_LLM_FREE_TARGETS": free},
    )
    monkeypatch.setattr(
        sys, "argv", ["run_llm.py", "--provider", "openrouter", "--smoke", "--max-requests", "1"]
    )
    assert run_llm.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["requests_used"] == len(calls) == 1
    assert result["providers"][1]["status"] == "skipped"
    assert result["recommended_default"] is None


@pytest.mark.parametrize("capture", [False, True])
def test_named_case_records_only_allowed_response_metadata(monkeypatch, capsys, capture):
    real_client = httpx.Client
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            headers={
                "x-ratelimit-remaining-requests": "7",
                "x-ratelimit-reset-requests": "untrusted-value",
                "x-unrelated": "private-value",
            },
            json={
                "choices": [
                    {
                        "message": {"content": '{"location":"Station Alder","capacity":17}'},
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    monkeypatch.setattr(
        run_llm.httpx,
        "Client",
        lambda **kwargs: real_client(**kwargs, transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(
        run_llm,
        "environment",
        lambda: {
            "GROQ_API_KEY": "test-placeholder",
            "HERBIE_LLM_FREE_TARGETS": "groq:openai/gpt-oss-120b",
        },
    )
    argv = [
        "run_llm.py",
        "--provider",
        "groq",
        "--case",
        "structured_prompt",
        "--max-requests",
        "1",
    ]
    if capture:
        argv.append("--capture-output")
    monkeypatch.setattr(sys, "argv", argv)

    assert run_llm.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["run_type"] == "diagnostic"
    assert report["recommended_default"] is None
    assert report["requests_used"] == len(requests) == 1
    (result,) = report["providers"][0]["cases"]
    assert result["case_id"] == "structured_prompt"
    assert result["quota_headers"] == {"x-ratelimit-remaining-requests": "7"}
    assert ("content" in result) is capture
    if capture:
        assert result["content"] == {"location": "Station Alder", "capacity": 17}
