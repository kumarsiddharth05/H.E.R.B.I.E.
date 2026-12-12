"""Generate text or schema-validated JSON with an explicitly selected cloud model."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import httpx

from herbie.llm import GenerationRequest, Message, generate
from herbie.llm_config import ADAPTERS, configured_targets, environment
from herbie.records import canonical_json


def read_messages(path: Path) -> tuple[Message, ...]:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError("message file must contain a JSON array")
    return tuple(Message(**record) for record in records)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--messages", type=Path)
    parser.add_argument("--system")
    parser.add_argument("--provider", choices=ADAPTERS)
    parser.add_argument("--model")
    parser.add_argument("--fallback", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--temperature", type=float, default=0)
    parser.add_argument("--max-output-tokens", type=int, default=256)
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("--retries", type=int, choices=range(4), default=1)
    parser.add_argument("--max-retry-wait", type=float, default=30)
    parser.add_argument("--schema", type=Path)
    parser.add_argument("--structured", choices=("native", "prompt"))
    parser.add_argument("--json", action="store_true", help="Emit the versioned response envelope")
    args = parser.parse_args(argv)
    if (args.prompt is None) == (args.messages is None):
        parser.error("supply one prompt or --messages")
    if args.structured and not args.schema:
        parser.error("--structured requires --schema")
    try:
        messages = (
            read_messages(args.messages) if args.messages else (Message("user", args.prompt),)
        )
        if args.system:
            messages = (Message("system", args.system), *messages)
        schema = json.loads(args.schema.read_text(encoding="utf-8")) if args.schema else None
    except (OSError, ValueError, TypeError, RecursionError):
        parser.error("could not read the message or schema JSON file")
    with httpx.Client(follow_redirects=False) as client:
        try:
            targets = configured_targets(
                client,
                environment(),
                provider=args.provider,
                model=args.model,
                fallback=args.fallback,
            )
        except ValueError as exc:
            parser.error(str(exc))
        result = generate(
            GenerationRequest(
                messages,
                args.temperature,
                args.max_output_tokens,
                args.timeout,
                (args.structured or "native") if args.schema else "text",
                schema,
            ),
            targets,
            retries=args.retries,
            max_wait=args.max_retry_wait,
        )
    if args.json:
        print(canonical_json(asdict(result)))
    else:
        for attempt in result.attempts:
            model = attempt.reported_model or attempt.requested_model or "unconfigured"
            different = attempt.reported_model not in (None, attempt.requested_model)
            if attempt.error or different or attempt.serving_provider or len(result.attempts) > 1:
                outcome = (
                    attempt.error.code
                    if attempt.error
                    else ("reported model differs" if different else "success")
                )
                route = f" via {attempt.serving_provider}" if attempt.serving_provider else ""
                print(
                    f"{attempt.provider}/{model}{route}: {outcome} ({attempt.next_action})",
                    file=sys.stderr,
                )
        if result.error:
            print(result.error.message, file=sys.stderr)
        elif isinstance(result.content, str):
            print(result.content)
        else:
            print(canonical_json(result.content))
    return int(result.status != "ok")


if __name__ == "__main__":
    raise SystemExit(main())
