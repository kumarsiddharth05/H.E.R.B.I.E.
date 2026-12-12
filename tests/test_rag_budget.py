import json
from pathlib import Path

import httpx
import pytest

from evaluation.run_rag import (
    PROMPT_RESERVE,
    RateBudget,
    openrouter_native_endpoints,
    openrouter_quota,
    save_report,
)

SUPER_VL = "nvidia/nemotron-3.5-super-vl:free"


def test_budget_keeps_a_reservation_before_another_call():
    reserve = PROMPT_RESERVE + 2048
    budget = RateBudget(maximum=4, tokens=2 * reserve - 1, output_tokens=2048)
    assert budget.permits() and not budget.permits(2)
    budget.calls = 3
    budget.tokens_used = reserve
    assert not budget.permits()


def test_budget_records_reasoning_count_from_usage():
    budget = RateBudget(maximum=2, tokens=20_000, output_tokens=2048)
    budget.response(
        httpx.Response(
            200,
            json={
                "usage": {"completion_tokens_details": {"reasoning_tokens": 781}},
                "choices": [{"message": {"reasoning": "ignored"}}],
            },
        )
    )
    budget.response(httpx.Response(200, json={"usage": {}}))
    assert budget.reasoning_tokens == [781]


@pytest.mark.parametrize("price, schema_capable", [("0.000001", True), ("0", False)])
def test_openrouter_preflight_rejects_unusable_routes(price, schema_capable):
    endpoint = {
        "provider_name": "Nvidia",
        "pricing": {"prompt": "0", "completion": price, "request": "0"},
        "supported_parameters": ["response_format", "structured_outputs"] if schema_capable else [],
    }
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"data": {"id": SUPER_VL, "endpoints": [endpoint]}}
            )
        )
    ) as client:
        with pytest.raises(ValueError, match="zero-price"):
            openrouter_native_endpoints(client, SUPER_VL)


def test_openrouter_preflight_uses_daily_free_requests_and_omits_sensitive_fields():
    def metadata(request):
        assert request.method == "GET" and request.url.path == "/api/v1/key"
        return httpx.Response(
            200,
            json={
                "data": {
                    "free_model_daily_requests": {"used": 17, "limit": 50, "remaining": 33},
                    "usage_daily": 0,
                    "label": "private-key-label",
                }
            },
        )

    with httpx.Client(transport=httpx.MockTransport(metadata)) as client:
        assert openrouter_quota(client, "test-placeholder") == {
            "used": 17,
            "limit": 50,
            "remaining": 33,
            "usage_daily": "0",
        }


def test_report_replacement_retries_a_temporary_windows_lock(monkeypatch, tmp_path):
    report_path = tmp_path / "report.json"
    report_path.write_text('{"saved": false}', encoding="utf-8")
    replace = Path.replace
    attempts = []

    def replace_after_unlock(self, target):
        attempts.append(target)
        if len(attempts) == 1:
            error = PermissionError("simulated report reader lock")
            error.winerror = 32
            raise error
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", replace_after_unlock)
    save_report(report_path, {"saved": True})
    assert len(attempts) == 2
    assert json.loads(report_path.read_text(encoding="utf-8")) == {"saved": True}
