
import os

import httpx
from dotenv import load_dotenv

load_dotenv()

TIMEOUT = 30

PROVIDERS = {
    "Groq": "GROQ_GPT_OSS_120B_API_KEY",
    "Cloudflare": "CLOUDFLARE_API_TOKEN",
    "Gemini": "GEMINI_API_KEY",
    "OpenRouter": "OPENROUTER_API_KEY",
    "NVIDIA": "NVIDIA_API_KEY",
}

results = {}


def heading(name):
    print("\n" + "=" * 70)
    print(name)
    print("=" * 70)


def get_json(name, url, headers, params=None):
    try:
        response = httpx.get(
            url,
            headers=headers,
            params=params,
            timeout=TIMEOUT,
        )

        print(f"HTTP Status: {response.status_code}")

        if response.status_code != 200:
            error = response.text

            for env_name in PROVIDERS.values():
                secret = os.getenv(env_name)
                if secret:
                    error = error.replace(secret, "[REDACTED]")

            print(error[:1000])
            results[name] = f"HTTP {response.status_code}"
            return None

        return response.json()

    except Exception as exc:
        print(f"Request failed: {type(exc).__name__}")
        results[name] = type(exc).__name__
        return None


def get_key(name):
    key = os.getenv(PROVIDERS[name])

    if not key:
        print(f"Missing: {PROVIDERS[name]}")
        results[name] = "Missing credentials"
        return None

    print("API key: Configured")
    return key


# ---------------------------------------------------------
# GROQ
# ---------------------------------------------------------

def test_groq():
    name = "Groq"
    heading(name)

    key = get_key(name)
    if not key:
        return

    data = get_json(
        name,
        "https://api.groq.com/openai/v1/models",
        {"Authorization": f"Bearer {key}"},
    )

    if data is None:
        return

    models = data.get("data", [])

    print(f"Available models: {len(models)}\n")

    for model in models:
        model_id = model.get("id", "")
        marker = " <-- HERBIE candidate" if "gpt-oss" in model_id else ""
        print(f"  {model_id}{marker}")

    results[name] = "Catalog accessible"


# ---------------------------------------------------------
# CLOUDFLARE
# ---------------------------------------------------------

def test_cloudflare():
    name = "Cloudflare"
    heading(name)

    token = get_key(name)
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID")

    if not token:
        return

    if not account_id:
        print("Missing: CLOUDFLARE_ACCOUNT_ID")
        results[name] = "Missing account ID"
        return

    print("Account ID: Configured")

    url = (
        "https://api.cloudflare.com/client/v4/accounts/"
        f"{account_id}/ai/models/search"
    )

    data = get_json(
        name,
        url,
        {"Authorization": f"Bearer {token}"},
        params={
            "search": "gpt-oss",
            "per_page": 100,
        },
    )

    if data is None:
        return

    if not data.get("success"):
        print("Cloudflare returned an unsuccessful result.")
        results[name] = "Catalog error"
        return

    models = data.get("result", [])

    print(f"Matching models: {len(models)}\n")

    for model in models:
        print(f"  {model.get('name')}")

    results[name] = "Catalog accessible"


# ---------------------------------------------------------
# GOOGLE GEMINI
# ---------------------------------------------------------

def test_gemini():
    name = "Gemini"
    heading(name)

    key = get_key(name)
    if not key:
        return

    url = "https://generativelanguage.googleapis.com/v1beta/models"

    models = []
    params = {"pageSize": 100}
    seen_tokens = set()

    while True:
        data = get_json(
            name,
            url,
            {"x-goog-api-key": key},
            params=params,
        )

        if data is None:
            return

        models.extend(data.get("models", []))

        next_token = data.get("nextPageToken")

        if not next_token or next_token in seen_tokens:
            break

        seen_tokens.add(next_token)
        params["pageToken"] = next_token

    generation_models = [
        model for model in models
        if "generateContent" in model.get(
            "supportedGenerationMethods", []
        )
    ]

    print(f"Generation models: {len(generation_models)}\n")

    for model in generation_models:
        model_id = model.get("name", "")
        marker = " <-- HERBIE candidate" if "flash" in model_id else ""

        print(f"  {model_id}{marker}")
        print(f"    Input limit: {model.get('inputTokenLimit', 'Unknown')}")
        print(f"    Output limit: {model.get('outputTokenLimit', 'Unknown')}")

    results[name] = "Catalog accessible"


# ---------------------------------------------------------
# OPENROUTER
# ---------------------------------------------------------

def test_openrouter():
    name = "OpenRouter"
    heading(name)

    key = get_key(name)
    if not key:
        return

    headers = {"Authorization": f"Bearer {key}"}

    data = get_json(
        name,
        "https://openrouter.ai/api/v1/models",
        headers,
    )

    if data is None:
        return

    models = data.get("data", [])
    free_models = []

    for model in models:
        model_id = model.get("id", "")
        pricing = model.get("pricing") or {}

        try:
            free_input = float(pricing.get("prompt", -1)) == 0
            free_output = float(pricing.get("completion", -1)) == 0
        except (ValueError, TypeError):
            continue

        if free_input and free_output:
            free_models.append(model)

    print(f"Total models: {len(models)}")
    print(f"Zero-price text models: {len(free_models)}\n")

    for model in free_models:
        print(f"  {model.get('id')}")
        print(f"    Context: {model.get('context_length', 'Unknown')}")

    print("\nChecking API key information...")

    key_data = get_json(
        name,
        "https://openrouter.ai/api/v1/key",
        headers,
    )

    if key_data is None:
        return

    info = key_data.get("data", {})

    print(f"  Free tier: {info.get('is_free_tier', 'Unknown')}")
    print(f"  Usage: {info.get('usage', 'Unknown')}")
    print(f"  Credit limit: {info.get('limit', 'Unknown')}")
    print(f"  Remaining limit: {info.get('limit_remaining', 'Unknown')}")

    results[name] = "Catalog and key accessible"


# ---------------------------------------------------------
# NVIDIA NIM
# ---------------------------------------------------------

def test_nvidia():
    name = "NVIDIA"
    heading(name)

    key = get_key(name)
    if not key:
        return

    data = get_json(
        name,
        "https://integrate.api.nvidia.com/v1/models",
        {"Authorization": f"Bearer {key}"},
    )

    if data is None:
        return

    models = data.get("data", [])

    candidates = (
        "nemotron",
        "minimax",
        "gpt-oss",
        "deepseek",
        "qwen",
        "kimi",
        "glm",
    )

    print(f"Available models: {len(models)}\n")

    for model in models:
        model_id = model.get("id", "")

        marker = (
            " <-- HERBIE candidate"
            if any(term in model_id.lower() for term in candidates)
            else ""
        )

        print(f"  {model_id}{marker}")

    results[name] = "Catalog accessible"


# ---------------------------------------------------------
# EXECUTION
# ---------------------------------------------------------

if __name__ == "__main__":

    print("H.E.R.B.I.E. — Provider Discovery")
    print("Mode: Catalog and credential checks only")
    print("Generation requests: 0")

    test_groq()
    test_cloudflare()
    test_gemini()
    test_openrouter()
    test_nvidia()

    heading("FINAL SUMMARY")

    for provider, status in results.items():
        print(f"{provider:<15} {status}")

    print("\nText-generation requests consumed: 0")
    print("No configuration changes made.")
    print("Catalog availability does not guarantee free inference.")
    print("Discovery complete.")
