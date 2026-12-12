"""Exact V2 routes and local qualification evidence. Discovery never runs in chat."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from herbie.llm_providers import CLOUDFLARE_GPT_OSS, SAMBANOVA_GPT_OSS

ProviderName = Literal["groq", "cloudflare", "sambanova", "inferbase", "ovhcloud"]


@dataclass(frozen=True)
class Route:
    label: str
    model: str
    keys: tuple[str, ...]
    reason: str
    reasoning: tuple[str, ...] = ()
    integrated: bool = True


EFFORT = ("low", "medium", "high")
ROUTES: dict[ProviderName, Route] = {
    "groq": Route(
        "Groq",
        "openai/gpt-oss-120b",
        ("GROQ_API_KEY", "GROQ_GPT_OSS_120B_API_KEY"),
        "Fresh-key V2 qualification pending.",
        EFFORT,
    ),
    "cloudflare": Route(
        "Cloudflare",
        CLOUDFLARE_GPT_OSS,
        ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"),
        "Owner-verified V2 preview.",
        EFFORT,
    ),
    "sambanova": Route(
        "SambaNova",
        SAMBANOVA_GPT_OSS,
        ("SAMBANOVA_API_KEY",),
        "Free account and V2 qualification required.",
        EFFORT,
    ),
    "inferbase": Route(
        "Inferbase",
        "openai-gpt-oss-120b",
        ("INFERBASE_API_KEY",),
        "Managed upstream and zero-cost enforcement are unverified.",
        integrated=False,
    ),
    "ovhcloud": Route(
        "OVHcloud",
        "gpt-oss-120b",
        ("OVH_CLOUD_API_KEY",),
        "Authenticated route is metered and free access is unverified.",
        integrated=False,
    ),
}


class Evidence(BaseModel):
    model: str
    credential_fingerprint: str | None = Field(default=None, repr=False)
    authenticated: bool | None = None
    model_available: bool | None = None
    free_confirmed: bool | None = None
    decide: bool | None = None
    compose: bool | None = None
    conversation: bool | None = None
    latency_ms: float | None = Field(default=None, ge=0)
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


def qualification(env: Mapping[str, str], provider: ProviderName) -> Evidence | None:
    path = evidence_path(env)
    try:
        with path.open(encoding="utf-8") as stream:
            data = json.loads(stream.read(64_000))
        result = Evidence.model_validate(data[provider])
    except (OSError, ValueError, TypeError, KeyError, ValidationError):
        return None
    if result.model != ROUTES[provider].model:
        return None
    if result.credential_fingerprint and not compare_digest(
        result.credential_fingerprint, credential_fingerprint(env, provider)
    ):
        return None
    if result.qualified and not result.credential_fingerprint:
        return None
    return result


def credential_fingerprint(env: Mapping[str, str], provider: ProviderName) -> str:
    key = v2_environment(env, provider).get(ROUTES[provider].keys[0], "").strip()
    return sha256(f"{provider}\0{key}".encode()).hexdigest()


def v2_environment(env: Mapping[str, str], provider: ProviderName) -> dict[str, str]:
    result = dict(env)
    if provider == "groq" and not result.get("GROQ_API_KEY"):
        result["GROQ_API_KEY"] = result.get("GROQ_GPT_OSS_120B_API_KEY", "")
    return result
