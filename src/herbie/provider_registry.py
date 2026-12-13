"""Exact V2 routes and local qualification evidence. Discovery never runs in chat."""

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from herbie.llm_providers import (
    CLOUDFLARE_GPT_OSS,
    NIM_LIGHTNING,
    NIM_SUPER,
    OPENROUTER_ULTRA,
    OVH_FREE_OLALA,
    SAMBANOVA_GPT_OSS,
)

ProviderName = Literal[
    "groq", "cloudflare", "sambanova", "inferbase", "ovhcloud", "gemini", "openrouter", "nvidia"
]


@dataclass(frozen=True)
class Route:
    label: str
    model: str
    keys: tuple[str, ...]
    reason: str
    reasoning: tuple[str, ...] = ()
    integrated: bool = True
    alternatives: tuple[str, ...] = ()
    routing_mode: Literal["native", "prompt"] = "native"
    output_limit: int | None = None

    @property
    def models(self) -> tuple[str, ...]:
        return (self.model, *self.alternatives)


EFFORT = ("low", "medium", "high")
ROUTES: dict[ProviderName, Route] = {
    "groq": Route(
        "Groq",
        "openai/gpt-oss-120b",
        ("GROQ_API_KEY", "GROQ_GPT_OSS_120B_API_KEY"),
        "Confirm this key belongs to a Groq Free organization.",
        EFFORT,
        alternatives=("openai/gpt-oss-20b", "qwen/qwen3.8-27b"),
    ),
    "cloudflare": Route(
        "Cloudflare",
        CLOUDFLARE_GPT_OSS,
        ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"),
        "Confirm the Workers Free account for this route.",
        EFFORT,
        alternatives=("@cf/openai/gpt-oss-20b",),
    ),
    "sambanova": Route(
        "SambaNova",
        SAMBANOVA_GPT_OSS,
        ("SAMBANOVA_API_KEY",),
        "Confirm this key belongs to a SambaNova Free account.",
        EFFORT,
    ),
    "inferbase": Route(
        "Inferbase",
        "openai-gpt-oss-120b",
        ("INFERBASE_API_KEY",),
        "Verify managed-only routing, no fallback and an active zero-cost allocation.",
        routing_mode="prompt",
        output_limit=1024,
    ),
    "ovhcloud": Route(
        "OVHcloud",
        OVH_FREE_OLALA,
        ("OVH_CLOUD_API_KEY",),
        "Only the anonymous Olala route has a verified zero-price catalog entry.",
        alternatives=("gpt-oss-120b",),
        routing_mode="prompt",
        output_limit=1024,
    ),
    "gemini": Route(
        "Google Gemini",
        "gemini-3.8-flash",
        ("GEMINI_API_KEY",),
        "A Gemini API key for a verified Free project is required.",
        routing_mode="prompt",
        alternatives=("gemini-3.6-flash", "gemini-3.1-flash-lite", "gemma-4-31b-it"),
    ),
    "nvidia": Route(
        "NVIDIA NIM",
        NIM_SUPER,
        ("NVIDIA_API_KEY",),
        "A key with NVIDIA Free Endpoint access is required.",
        alternatives=(
            "nvidia/nemotron-3-ultra-550b-a55b",
            NIM_LIGHTNING,
            "minimaxai/minimax-m3.1-flash",
            "mistralai/mistral-large-4-1t-a52b",
        ),
        routing_mode="prompt",
    ),
    "openrouter": Route(
        "OpenRouter",
        "nvidia/nemotron-3.5-super-vl:free",
        ("OPENROUTER_API_KEY",),
        "An OpenRouter key and a current zero-price route are required.",
        alternatives=(OPENROUTER_ULTRA, "nvidia/nemotron-3.5-lightning:free"),
        routing_mode="prompt",
    ),
}


@dataclass(frozen=True)
class ModelProfile:
    label: str
    latency: float
    routing: Literal["native", "prompt"] = "prompt"
    reasoning: Literal["", "low", "minimal", "none"] = ""
    decide: int = 640
    compose: tuple[int, int, int] = (1024, 2048, 4096)
    timeout: int = 28
    experimental: bool = False
    streaming: bool = True

    decide_reasoning: str | None = None
    compose_timeout: int | None = None


MODELS: dict[tuple[ProviderName, str], ModelProfile] = {
    ("groq", "openai/gpt-oss-120b"): ModelProfile("GPT-OSS 120B", 2.32, "native", "low"),
    ("groq", "openai/gpt-oss-20b"): ModelProfile("GPT-OSS 20B", 1.70, "native", "low"),
    ("groq", "qwen/qwen3.8-27b"): ModelProfile("Qwen 3.8 27B", 1.40, "native", "none"),
    ("cloudflare", CLOUDFLARE_GPT_OSS): ModelProfile("GPT-OSS 120B", 3.83, "native", "low"),
    ("cloudflare", "@cf/openai/gpt-oss-20b"): ModelProfile("GPT-OSS 20B", 3.23, "prompt", "low"),
    ("gemini", "gemini-3.8-flash"): ModelProfile(
        "Gemini 3.8 Flash", 16.20, "native", "low", 1024, (1280, 2048, 3072), 35
    ),
    ("gemini", "gemini-3.6-flash"): ModelProfile(
        "Gemini 3.6 Flash",
        5.71,
        "native",
        "low",
        640,
        (1280, 2048, 3072),
        45,
        decide_reasoning="minimal",
        compose_timeout=65,
    ),
    ("gemini", "gemini-3.1-flash-lite"): ModelProfile(
        "Gemini 3.1 Flash-Lite", 3.29, "native", "minimal", 768, (1024, 1536, 2304), 28
    ),
    ("gemini", "gemma-4-31b-it"): ModelProfile(
        "Gemma 4 31B", 36.00, decide=1536, compose=(2048, 3072, 4096), timeout=50, experimental=True
    ),
    ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b"): ModelProfile(
        "Nemotron Ultra 550B",
        8.02,
        decide=640,
        compose=(2048, 3072, 4096),
        timeout=50,
        decide_reasoning="none",
        compose_timeout=80,
    ),
    ("nvidia", NIM_SUPER): ModelProfile(
        "Nemotron Super VL 120B",
        18.92,
        "native",
        decide=4096,
        compose=(4096, 4096, 6144),
        timeout=45,
    ),
    ("nvidia", NIM_LIGHTNING): ModelProfile(
        "Nemotron Lightning 30B", 9.98, decide=4096, compose=(4096, 4096, 6144), timeout=45
    ),
    ("nvidia", "minimaxai/minimax-m3.1-flash"): ModelProfile(
        "MiniMax M3.1 Flash",
        43.26,
        decide=4096,
        compose=(4096, 4096, 6144),
        timeout=50,
        experimental=True,
    ),
    ("nvidia", "mistralai/mistral-large-4-1t-a52b"): ModelProfile(
        "Mistral Large 4 1T",
        43.38,
        decide=3072,
        compose=(4096, 4096, 6144),
        timeout=50,
        experimental=True,
    ),
    ("openrouter", "nvidia/nemotron-3.5-super-vl:free"): ModelProfile(
        "Nemotron Super VL", 5.76, "native", decide=4096, compose=(4096, 4096, 6144), timeout=42
    ),
    ("openrouter", OPENROUTER_ULTRA): ModelProfile(
        "Nemotron Ultra 550B", 8.73, decide=1536, compose=(2048, 3072, 4096), timeout=40
    ),
    ("openrouter", "nvidia/nemotron-3.5-lightning:free"): ModelProfile(
        "Nemotron Lightning", 8.62, decide=4096, compose=(4096, 4096, 6144), timeout=42
    ),
}

# These two exact routes already passed live Decide and Compose at checkpoint 9b2335b.
BASELINE_MODELS = {("groq", ROUTES["groq"].model), ("cloudflare", CLOUDFLARE_GPT_OSS)}


class Evidence(BaseModel):
    model: str
    credential_fingerprint: str | None = Field(default=None, repr=False)
    authenticated: bool | None = None
    model_available: bool | None = None
    free_confirmed: bool | None = None
    managed_no_fallback: bool = False
    application_qualified: bool = False
    decide: bool | None = None
    compose: bool | None = None
    conversation: bool | None = None
    answer_quality: Literal["passed", "review_required"] | None = None
    latency_ms: float | None = Field(default=None, ge=0)
    retry_at: datetime | None = None
    quota_headers: dict[str, str] = Field(default_factory=dict)
    failure: (
        Literal[
            "authentication",
            "billing",
            "rate_limit",
            "unavailable",
            "unsupported_feature",
            "output_limit",
            "invalid_output",
            "invalid_response",
            "timeout",
            "connection",
        ]
        | None
    ) = None

    def cooldown(self) -> int:
        if self.retry_at is None or self.retry_at.tzinfo is None:
            return 0
        return max(0, math.ceil((self.retry_at - datetime.now(UTC)).total_seconds()))

    @property
    def compatible(self) -> bool:
        return self.decide is True and self.compose is True

    @property
    def qualified(self) -> bool:
        return all(
            (
                self.authenticated,
                self.model_available,
                self.free_confirmed,
                self.decide,
                self.compose,
                self.conversation,
            )
        )


def evidence_path(env: Mapping[str, str]) -> Path:
    return Path(env.get("HERBIE_V2_QUALIFICATIONS", "data/v2-provider-qualifications.json"))


def qualification(
    env: Mapping[str, str], provider: ProviderName, model: str | None = None
) -> Evidence | None:
    path = evidence_path(env)
    try:
        with path.open(encoding="utf-8") as stream:
            data = json.loads(stream.read(64_000))
        selected = model or ROUTES[provider].model
        result = Evidence.model_validate(data.get(f"{provider}:{selected}", data.get(provider)))
    except (OSError, ValueError, TypeError, KeyError, ValidationError):
        return None
    if result.model != selected or selected not in ROUTES[provider].models:
        return None
    if result.credential_fingerprint and not compare_digest(
        result.credential_fingerprint, credential_fingerprint(env, provider)
    ):
        # An older per-model proof may belong to a different key.
        try:
            result = Evidence.model_validate(data.get(provider))
        except ValidationError:
            return None
        if (
            result.model != selected
            or not result.credential_fingerprint
            or not compare_digest(
                result.credential_fingerprint, credential_fingerprint(env, provider)
            )
        ):
            return None
    if (
        result.free_confirmed or result.managed_no_fallback or result.application_qualified
    ) and not result.credential_fingerprint:
        return None
    return result


def credential_fingerprint(env: Mapping[str, str], provider: ProviderName) -> str:
    keys = ROUTES[provider].keys[:1] if provider == "groq" else ROUTES[provider].keys
    mapped = v2_environment(env, provider)
    values = "\0".join(mapped.get(name, "").strip() for name in keys)
    return sha256(f"{provider}\0{values}".encode()).hexdigest()


def v2_environment(env: Mapping[str, str], provider: ProviderName) -> dict[str, str]:
    result = dict(env)
    if provider == "groq" and result.get("GROQ_GPT_OSS_120B_API_KEY"):
        result["GROQ_API_KEY"] = result["GROQ_GPT_OSS_120B_API_KEY"]
    return result


_evidence_lock = Lock()


def save_evidence(env: Mapping[str, str], provider: ProviderName, evidence: Evidence) -> None:
    """Update a credential-bound route record without discarding the other providers."""
    path = evidence_path(env)
    with _evidence_lock:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        data[f"{provider}:{evidence.model}"] = evidence.model_dump(mode="json")
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False
            ) as out:
                temporary = Path(out.name)
                json.dump(data, out, ensure_ascii=False, indent=2)
                out.write("\n")
            temporary.replace(path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
