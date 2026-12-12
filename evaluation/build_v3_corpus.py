"""Build a separate V3 SQLite corpus from approved Wikipedia acquisition artifacts."""

import argparse
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from herbie.ingestion import ingest
from herbie.records import WikidataIdentity, load_snapshot, parse_document, sha256


def add_pack(path, sources, identities):
    pack = json.loads(path.read_text(encoding="utf-8"))
    if pack["schema_version"] != 1:
        raise ValueError("unsupported staged source pack")
    for article in pack["articles"]:
        sections = [
            {
                "path": part["section_path"],
                "text": part["text"],
                "content_hash": part["content_hash"],
            }
            for part in article["sections"]
        ]
        text = "\n\n".join(part["text"] for part in sections)
        source = parse_document(
            {
                **{key: value for key, value in article.items() if key != "sections"},
                "extraction_scope": "full_article",
                "text": text,
                "content_hash": sha256(text),
                "sections": sections,
            }
        )
        if source.document_id in sources:
            previous = sources[source.document_id]
            if (
                previous.title != source.title
                or not source.revision_id
                or (previous.revision_id and source.revision_id < previous.revision_id)
            ):
                raise ValueError("pack conflicts with a newer or differently named source")
        sources[source.document_id] = source
        record = pack["wikidata"].get(source.title)
        if record:
            identity = WikidataIdentity(**record)
            if identity.wikipedia_title != source.title:
                raise ValueError("staged Wikidata does not match the source title")
            identities[source.title] = identity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--baseline-db", type=Path)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--pack", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    if args.baseline_db and args.db.resolve() == args.baseline_db.resolve():
        parser.error("use a separate V3 database")
    try:
        sources = load_snapshot(args.base)
        identities = {}
        if args.baseline_db:
            with closing(
                sqlite3.connect(args.baseline_db.resolve().as_uri() + "?mode=ro", uri=True)
            ) as db:
                identities = {
                    title: WikidataIdentity(**json.loads(raw))
                    for title, raw in db.execute(
                        "SELECT title, wikidata FROM documents WHERE wikidata IS NOT NULL"
                    )
                }
        for pack in args.pack:
            add_pack(pack, sources, identities)
        print(json.dumps(asdict(ingest(args.db, sources, identities, prune=False)), sort_keys=True))
    except (OSError, ValueError, sqlite3.Error, TypeError, KeyError) as exc:
        parser.exit(1, f"V3 corpus build failed: {exc}\n")


if __name__ == "__main__":
    main()
