"""Launch the browser workspace API on IPv4 loopback."""

import argparse
import os
from pathlib import Path

import uvicorn
from starlette.middleware.trustedhost import TrustedHostMiddleware

from herbie.llm_config import DEFAULT_MODELS, environment
from herbie.llm_providers import CLOUDFLARE_GPT_OSS


def configure_local(
    *, offline: bool = False, verified_groq: bool = False, prefer_expanded_corpus: bool = False
) -> None:
    env = environment()
    pilot = Path("data/module2-smoke.sqlite")
    expanded = Path("data/v3-knowledge.sqlite")
    if not env.get("HERBIE_API_KNOWLEDGE_DB"):
        if prefer_expanded_corpus and expanded.is_file():
            os.environ["HERBIE_API_KNOWLEDGE_DB"] = str(expanded)
        elif pilot.is_file() and not Path("data/knowledge.sqlite").is_file():
            os.environ["HERBIE_API_KNOWLEDGE_DB"] = str(pilot)

    if prefer_expanded_corpus:
        if not env.get("HERBIE_API_UPSTREAM_TIMEOUT"):
            os.environ["HERBIE_API_UPSTREAM_TIMEOUT"] = "50"
        if not env.get("HERBIE_API_REQUEST_TIMEOUT"):
            os.environ["HERBIE_API_REQUEST_TIMEOUT"] = "110"

    if offline:
        os.environ.update(
            UPSTASH_VECTOR_REST_URL="",
            UPSTASH_VECTOR_REST_TOKEN="",
            HERBIE_LLM_PROVIDER="groq",
            HERBIE_GROQ_MODEL=DEFAULT_MODELS["groq"],
            HERBIE_LLM_FREE_TARGETS="",
            HERBIE_LLM_FALLBACK="false",
        )
    elif not verified_groq and env.get("HERBIE_ENGINE") == "v2":
        # The provider registry checks free eligibility for the selected key.
        if not env.get("GROQ_API_KEY") and env.get("GROQ_GPT_OSS_120B_API_KEY"):
            os.environ["GROQ_API_KEY"] = env["GROQ_GPT_OSS_120B_API_KEY"]
    elif verified_groq:
        key = env.get("GROQ_API_KEY") or env.get("GROQ_GPT_OSS_120B_API_KEY")
        if not key:
            raise ValueError("Set a verified free Groq key in the ignored project environment")
        model = DEFAULT_MODELS["groq"]
        free = [f"groq:{model}"]
        cloudflare = f"cloudflare:{CLOUDFLARE_GPT_OSS}"
        approved = env.get("HERBIE_LLM_FREE_TARGETS", "").split(",")
        if env.get("HERBIE_ENGINE") == "v2" and cloudflare in map(str.strip, approved):
            free.append(cloudflare)
        os.environ.update(
            GROQ_API_KEY=key,
            HERBIE_LLM_PROVIDER="groq",
            HERBIE_GROQ_MODEL=model,
            HERBIE_LLM_FREE_TARGETS=",".join(free),
            HERBIE_LLM_FALLBACK="false",
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("v1", "v2"))
    parser.add_argument("--prefer-expanded-corpus", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--offline", action="store_true", help="Disable hosted retrieval and generation"
    )
    mode.add_argument(
        "--use-verified-groq",
        action="store_true",
        help="Select the existing free GPT-OSS 120B key after confirming available quota",
    )
    args = parser.parse_args()
    if args.engine:
        os.environ["HERBIE_ENGINE"] = args.engine
    try:
        configure_local(
            offline=args.offline,
            verified_groq=args.use_verified_groq,
            prefer_expanded_corpus=args.prefer_expanded_corpus,
        )
    except ValueError as exc:
        parser.error(str(exc))

    from herbie.api import app

    local = TrustedHostMiddleware(app, allowed_hosts=["localhost", "127.0.0.1"])
    uvicorn.run(local, host="127.0.0.1", port=8000, proxy_headers=False)


if __name__ == "__main__":
    main()
