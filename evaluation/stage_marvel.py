"""Stage revision-pinned Marvel passages locally, without contacting Upstash."""

import argparse
import json
from pathlib import Path

from evaluation.stage_venom import collect
from herbie.llm_config import environment
from herbie.normalize import TOKEN, coverage
from herbie.records import sha256
from herbie.wikipedia import AcquisitionError

REGISTRY = Path("data/marvel-entities.json")


def stage(records, contact, limit):
    passages = []
    failures = []
    for index, entity in enumerate(records):
        article_limit = len(passages) + (limit - len(passages)) // (len(records) - index)
        title = entity["wikipedia_title"]
        try:
            pack = collect(contact, (title,))
        except (AcquisitionError, OSError, ValueError) as exc:
            failures.append({"title": title, "error": str(exc)})
            continue
        article = pack["articles"][0]
        if article["title"] != title:
            failures.append({"title": title, "error": "unexpected canonical title"})
            continue
        identity = pack["wikidata"].get(title)
        if identity:
            entity["wikidata_id"] = identity["qid"]
            source = {"url": identity["canonical_url"], "revision": identity["revision_id"]}
            if source not in entity["sources"]:
                entity["sources"].append(source)
            if identity["instance_of"]:
                entity["facts"]["instance_of"] = {
                    "value": identity["instance_of"],
                    "source": source,
                }
        for section in article["sections"]:
            section_title = " / ".join(section["section_path"]) or "Lead"
            prose = section["text"]
            source = {key: value for key, value in article.items() if key != "sections"}
            tokens = list(TOKEN.finditer(prose))
            boundaries = {i for i, token in enumerate(tokens, 1) if token.group() in ".?!"}
            start = 0
            while start < len(tokens) and len(passages) < article_limit:
                target = min(start + 375, len(tokens))
                end = (
                    len(tokens)
                    if len(tokens) <= start + 450
                    else min(
                        (i for i in range(start + 300, start + 451) if i in boundaries),
                        key=lambda i: abs(i - target),
                        default=target,
                    )
                )
                text = prose[tokens[start].start() : tokens[end - 1].end()]
                digest = sha256(text)
                scope, _ = coverage(f"{section_title} {text}")
                identifier = sha256(
                    json.dumps(
                        [
                            article["document_id"],
                            article["revision_id"],
                            section_title,
                            start,
                            digest,
                        ]
                    )
                )
                passages.append(
                    dict(
                        source,
                        passage_id=identifier,
                        entity_id=entity["entity_id"],
                        article_title=title,
                        section_title=section_title,
                        continuity=scope,
                        content_hash=digest,
                        text=text,
                    )
                )
                if end == len(tokens):
                    break
                start = next((i for i in range(end - 50, end - 39) if i in boundaries), end - 50)
    return passages, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/v33-staged.json"))
    parser.add_argument("--limit", type=int, choices=range(1, 501), default=500, metavar="1–500")
    parser.add_argument("--refresh-registry", action="store_true")
    args = parser.parse_args()
    contact = environment().get("HERBIE_WIKIMEDIA_CONTACT", "").strip()
    if not contact or not contact.isascii() or not contact.isprintable():
        parser.error("Configure HERBIE_WIKIMEDIA_CONTACT")
    records = json.loads(REGISTRY.read_text(encoding="utf-8"))
    rows, failures = stage(records, contact, args.limit)
    args.output.write_text(
        json.dumps({"passages": rows, "failures": failures}, indent=2), encoding="utf-8"
    )
    if args.refresh_registry:
        REGISTRY.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    print(f"Staged {len(rows)} passages; {len(failures)} article failures")


if __name__ == "__main__":
    main()
