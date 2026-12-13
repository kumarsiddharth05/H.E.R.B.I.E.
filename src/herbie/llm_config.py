"""Select configurable cloud targets with a free-access gate."""

import os
import re
from collections.abc import Mapping

import httpx
from dotenv import dotenv_values

from herbie.llm import Target
from herbie.llm_providers import (
    CLOUDFLARE_GPT_OSS,
    SAMBANOVA_GPT_OSS,
    CloudflareProvider,
    GeminiProvider,
    GroqProvider,
    NvidiaNimProvider,
    OpenRouterProvider,
    SambaNovaProvider,
    excluded_model,
)

ADAPTERS = {
    "groq": (GroqProvider, "GROQ_API_KEY"),
    "gemini": (GeminiProvider, "GEMINI_API_KEY"),
    "openrouter": (OpenRouterProvider, "OPENROUTER_API_KEY"),
    "nvidia": (NvidiaNimProvider, "NVIDIA_API_KEY"),
    "cloudflare": (CloudflareProvider, "CLOUDFLARE_API_TOKEN"),
    "sambanova": (SambaNovaProvider, "SAMBANOVA_API_KEY"),
}
DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-120b",
    "openrouter": "nvidia/nemotron-3.5-super-vl:free",
    "gemini": "gemini-3.8-flash",
}


def environment() -> dict[str, str]:
    values = dotenv_values(".env", interpolate=False)
    return {**{key: value for key, value in values.items() if value is not None}, **os.environ}


def configured_targets(
    client: httpx.Client,
    env: Mapping[str, str],
    *,
    provider: str | None = None,
    model: str | None = None,
    fallback: bool | None = None,
    v3_models: bool = False,
) -> tuple[Target, ...]:
    order = [
        name.strip() for name in env.get("HERBIE_LLM_PROVIDER_ORDER", "").split(",") if name.strip()
    ]
    selected = provider or env.get("HERBIE_LLM_PROVIDER", "").strip()
    use_defaults = not selected and not order and model is None
    order = order or list(DEFAULT_MODELS)
    primary = selected or order[0]
    if fallback is None:
        setting = env.get("HERBIE_LLM_FALLBACK")
        fallback = use_defaults if setting is None else setting.strip().lower() in ("1", "true")
    destination = list(dict.fromkeys([primary, *(order if fallback else [])]))
    free = {entry.strip() for entry in env.get("HERBIE_LLM_FREE_TARGETS", "").split(",")}
    targets = []
    for name in destination:
        if name not in ADAPTERS:
            raise ValueError("unsupported provider in LLM selection or priority list")
        if name in {"cloudflare", "sambanova"} and name != primary:
            continue
        adapter, key_name = ADAPTERS[name]
        default_model = (
            env.get("CLOUDFLARE_LLM_MODEL", CLOUDFLARE_GPT_OSS)
            if name == "cloudflare"
            else SAMBANOVA_GPT_OSS
            if name == "sambanova"
            else DEFAULT_MODELS.get(name, "")
        )
        selection = (
            model
            if name == primary and model is not None
            else env.get(f"HERBIE_{name.upper()}_MODEL", default_model)
        ).strip()
        key = (
            (env.get("GROQ_GPT_OSS_120B_API_KEY") or env.get(key_name, "")).strip()
            if name == "groq"
            else env.get(key_name, "").strip()
        )
        account = env.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
        issue = None
        if not selection:
            issue = f"Set HERBIE_{name.upper()}_MODEL to an explicit model ID"
        elif name == "cloudflare" and selection not in (
            CLOUDFLARE_GPT_OSS,
            "@cf/openai/gpt-oss-20b" if v3_models else CLOUDFLARE_GPT_OSS,
        ):
            issue = "Cloudflare requires the exact Workers AI GPT-OSS 120B model ID"
        elif name == "sambanova" and selection != SAMBANOVA_GPT_OSS:
            issue = "SambaNova requires the exact GPT-OSS 120B model ID"
        elif name == "cloudflare" and not re.fullmatch(r"[0-9a-fA-F]{32}", account):
            issue = "CLOUDFLARE_ACCOUNT_ID is missing or invalid"
        elif name != "cloudflare" and not re.fullmatch(
            r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)?(?::free)?", selection
        ):
            issue = "Configured model identifier has an invalid form"
        elif excluded_model(selection) and not (
            v3_models
            and (name, selection)
            in {("groq", "openai/gpt-oss-20b"), ("cloudflare", "@cf/openai/gpt-oss-20b")}
        ):
            issue = "Only the 120B GPT-OSS variant is in scope"
        elif name == "openrouter" and not selection.endswith(":free"):
            issue = "OpenRouter requires an explicit :free model ID"
        elif not key:
            issue = f"{key_name} is not configured"
        elif not key.isascii() or not key.isprintable() or any(char.isspace() for char in key):
            issue = f"{key_name} is invalid"
        elif f"{name}:{selection}" not in free:
            issue = "Provider and model are not confirmed free in HERBIE_LLM_FREE_TARGETS"
        instance = None
        if not issue:
            instance = (
                CloudflareProvider(client, key, account)
                if name == "cloudflare"
                else adapter(client, key)
            )
        targets.append(Target(name, selection or None, instance, issue))
    return tuple(targets)
