
import json
import os
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

TIMEOUT = 90
MAX_TOKENS = 4096

PROMPT = (
    "Why does Doctor Doom hate Reed Richards? "
    "Explain the psychological motivation in "
    "approximately 100 words. Focus on Marvel Comics."
)

PROVIDERS = {
    "Groq": {
        "key": "GROQ_GPT_OSS_120B_API_KEY",
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "models": [
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "qwen/qwen3.8-27b",
        ],
    },
    "Cloudflare": {
        "key": "CLOUDFLARE_API_TOKEN",
        "url": (
            "https://api.cloudflare.com/client/v4/accounts/"
            + os.getenv("CLOUDFLARE_ACCOUNT_ID", "")
            + "/ai/v1/chat/completions"
        ),
        "models": [
            "@cf/openai/gpt-oss-120b",
            "@cf/openai/gpt-oss-20b",
        ],
    },
    "Gemini": {
        "key": "GEMINI_API_KEY",
        "url": (
            "https://generativelanguage.googleapis.com"
            "/v1beta/models"
        ),
        "models": [
            "gemini-3.8-flash",
            "gemini-3.6-flash",
            "gemini-3.1-flash-lite",
            "gemini-2.5-flash",
            "gemma-4-31b-it",
        ],
    },
    "OpenRouter": {
        "key": "OPENROUTER_API_KEY",
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "models": [
            "nvidia/nemotron-3.5-super-vl:free",
            "nvidia/nemotron-3-ultra-550b-a55b:free",
            "nvidia/nemotron-3.5-lightning:free",
            "google/gemma-4-31b-it:free",
            "meta/muse-ember-1.1:free",
        ],
    },
    "NVIDIA": {
        "key": "NVIDIA_API_KEY",
        "url": (
            "https://integrate.api.nvidia.com"
            "/v1/chat/completions"
        ),
        "models": [
            "nvidia/nemotron-3-ultra-550b-a55b",
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "minimaxai/minimax-m3.1-flash",
            "moonshotai/kimi-k3.1-pro",
            "mistralai/mistral-large-4-1t-a52b",
            "z-ai/glm-5.3-flash",
        ],
    },
}

history = []
request_count = 0


def redact(value):
    text = str(value)

    for config in PROVIDERS.values():
        secret = os.getenv(config["key"])
        if secret:
            text = text.replace(secret, "[REDACTED]")

    return text


def test_model(provider, model):
    global request_count

    config = PROVIDERS[provider]
    key = os.getenv(config["key"])

    if not key:
        print("API key missing.")
        return

    if provider == "Cloudflare":
        if not os.getenv("CLOUDFLARE_ACCOUNT_ID"):
            print("Cloudflare account ID missing.")
            return

    if provider == "OpenRouter" and not model.endswith(":free"):
        print("Blocked: not an explicit free model.")
        return

    print(f"\nProvider: {provider}")
    print(f"Model: {model}")
    print(f"Maximum output tokens: {MAX_TOKENS}")

    confirm = input(
        "Confirmed free access for this model? (y/n): "
    ).strip().lower()

    if confirm != "y":
        print("Test cancelled.")
        return

    if provider == "Gemini":
        url = f"{config['url']}/{model}:generateContent"

        headers = {
            "x-goog-api-key": key,
            "Content-Type": "application/json",
        }

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": PROMPT}],
                }
            ],
            "generationConfig": {
                "temperature": 0.4,
                "maxOutputTokens": MAX_TOKENS,
            },
        }

    else:
        url = config["url"]

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }

        payload = {
            "model": model,
            "messages": [
                {"role": "user", "content": PROMPT}
            ],
            "temperature": 0.4,
            "max_tokens": MAX_TOKENS,
            "stream": False,
        }

        if provider == "OpenRouter":
            payload["provider"] = {
                "max_price": {
                    "prompt": 0,
                    "completion": 0,
                },
                "allow_fallbacks": False,
            }

    started = time.perf_counter()
    request_count += 1

    try:
        response = httpx.post(
            url,
            headers=headers,
            json=payload,
            timeout=TIMEOUT,
        )

        elapsed = round(time.perf_counter() - started, 2)

        print("\nHTTP Status:", response.status_code)
        print("Latency:", elapsed, "seconds")

        record = {
            "provider": provider,
            "model": model,
            "status": response.status_code,
            "latency": elapsed,
        }

        print("\nRate-limit information:")

        for name, value in response.headers.items():
            if (
                "ratelimit" in name.lower()
                or "rate-limit" in name.lower()
                or name.lower() == "retry-after"
            ):
                print(f"  {name}: {redact(value)}")

        if response.status_code != 200:
            error = redact(response.text)[:2000]
            print("\nError:", error)
            record["result"] = "Failed"
            record["error"] = error
            history.append(record)
            return

        data = response.json()
        answer = ""
        finish_reason = None
        usage = {}
        actual_model = data.get("model", model)

        if provider == "Gemini":
            candidates = data.get("candidates", [])

            if candidates:
                candidate = candidates[0]
                parts = candidate.get(
                    "content", {}
                ).get("parts", [])

                answer = "\n".join(
                    part.get("text", "")
                    for part in parts
                    if not part.get("thought", False)
                )

                finish_reason = candidate.get("finishReason")

            usage = data.get("usageMetadata", {})
            actual_model = data.get("modelVersion", model)

        else:
            choices = data.get("choices", [])

            if choices:
                choice = choices[0]

                answer = (
                    choice.get("message", {}).get("content")
                    or ""
                )

                finish_reason = choice.get("finish_reason")

            usage = data.get("usage", {})

        print("\nActual model:", actual_model)
        print("Finish reason:", finish_reason)

        print("\n" + "-" * 60)
        print("MODEL RESPONSE")
        print("-" * 60)

        if answer:
            print(redact(answer))
        else:
            print("No final answer returned.")

        print("\nTOKEN USAGE")
        print(json.dumps(usage, indent=2))

        record.update({
            "result": "Responded" if answer else "Empty output",
            "actual_model": actual_model,
            "finish_reason": finish_reason,
            "usage": usage,
            "answer": redact(answer),
        })

        history.append(record)

    except httpx.TimeoutException:
        print("\nRequest timed out. No automatic retry.")

        history.append({
            "provider": provider,
            "model": model,
            "result": "Timeout",
        })

    except Exception as exc:
        print("\nError:", redact(exc))

        history.append({
            "provider": provider,
            "model": model,
            "result": type(exc).__name__,
        })


def show_summary():
    print("\n" + "=" * 65)
    print("H.E.R.B.I.E. INFERENCE TEST SUMMARY")
    print("=" * 65)

    for item in history:
        print(
            f"{item['provider']} | "
            f"{item['model']} | "
            f"{item['result']} | "
            f"HTTP {item.get('status', 'N/A')} | "
            f"{item.get('latency', 'N/A')}s"
        )

    print("\nInference attempts:", request_count)


def main():
    routes = []

    for provider, config in PROVIDERS.items():
        for model in config["models"]:
            routes.append((provider, model))

    while True:
        print("\n" + "=" * 65)
        print("H.E.R.B.I.E. — Manual Inference Testing")
        print("=" * 65)

        for index, (provider, model) in enumerate(routes, 1):
            print(f"{index:2}. {provider}: {model}")

        print("\nS. Show test summary")
        print("Q. Exit")
        print(f"\nRequests attempted: {request_count}")

        choice = input("\nSelect a model: ").strip().lower()

        if choice == "q":
            show_summary()

            if history:
                with open(
                    "provider_test_results.json",
                    "w",
                    encoding="utf-8",
                ) as file:
                    json.dump(
                        history, file,
                        indent=2,
                        ensure_ascii=False,
                    )

                print("\nResults saved to provider_test_results.json")

            break

        if choice == "s":
            show_summary()
            continue

        if choice.isdigit():
            index = int(choice) - 1

            if 0 <= index < len(routes):
                provider, model = routes[index]
                test_model(provider, model)
                continue

        print("Invalid selection.")


if __name__ == "__main__":
    main()
