"""Launch the browser workspace API on IPv4 loopback."""

import argparse
import os
from pathlib import Path

import uvicorn
from starlette.middleware.trustedhost import TrustedHostMiddleware

from herbie.llm_config import DEFAULT_MODELS, environment
from herbie.llm_providers import CLOUDFLARE_GPT_OSS


def configure_local(*, offline: bool = False, verified_groq: bool = False) -> None:
    env = environment()
    pilot = Path("data/module2-smoke.sqlite")
    if not env.get("HERBIE_API_KNOWLEDGE_DB") and not Path("data/knowledge.sqlite").is_file():
        if pilot.is_file():
            os.environ["HERBIE_API_KNOWLEDGE_DB"] = str(pilot)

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
        configure_local(offline=args.offline, verified_groq=args.use_verified_groq)
    except ValueError as exc:
        parser.error(str(exc))

    from herbie.api import app

    local = TrustedHostMiddleware(app, allowed_hosts=["localhost", "127.0.0.1"])
    uvicorn.run(local, host="127.0.0.1", port=8000, proxy_headers=False)


if __name__ == "__main__":
    main()
