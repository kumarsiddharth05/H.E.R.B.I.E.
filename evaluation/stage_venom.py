"""Build a local, revision-pinned Venom source pack without touching the live index."""

import argparse
import json
import os
import re
from dataclasses import asdict
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import Request

from herbie.normalize import coverage, normalize_text
from herbie.records import sha256
from herbie.wikidata import fetch_entities
from herbie.wikipedia import API, AcquisitionError, WikipediaClient, request_json

TITLES = ("Venom (character)", "Eddie Brock", "Symbiote (comics)", "Carnage (character)")
EXPANSION = ("Venom (2018 film)", "Venom: Let There Be Carnage", "King in Black")
SYMBIOTES = ("Flash Thompson", "Knull (character)", "Maximum Carnage", "Venom: The Last Dance")
HEADINGS = {"h2", "h3", "h4", "h5", "h6"}
OMIT = {"table", "aside", "sup", "style", "script", "figure"}
END_SECTIONS = {"references", "external links", "see also", "further reading", "notes"}


class ArticleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.path: list[tuple[str, str]] = []
        self.sections: dict[tuple[str, ...], list[str]] = {}
        self.omit: list[str] = []
        self.current = ""
        self.parts: list[str] = []
        self.skip_section = False

    def handle_starttag(self, tag, attrs):
        if tag in OMIT:
            self.omit.append(tag)
        if not self.omit and tag in HEADINGS | {"p"}:
            self.current, self.parts = tag, []

    def handle_data(self, data):
        if self.current and not self.omit:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.omit:
            if tag == self.omit[-1]:
                self.omit.pop()
            return
        if tag != self.current:
            return
        value = re.sub(r"\s+", " ", "".join(self.parts)).strip()
        self.current = ""
        if not value:
            return
        if tag in HEADINGS:
            while self.path and self.path[-1][0] >= tag:
                self.path.pop()
            self.path.append((tag, value))
            self.skip_section = any(title.casefold() in END_SECTIONS for _, title in self.path)
        elif not self.skip_section:
            self.sections.setdefault(tuple(name for _, name in self.path), []).append(value)


def collect(contact: str, titles: tuple[str, ...] = TITLES) -> dict:
    wiki = WikipediaClient(contact, retries=0)
    articles = []
    for title in titles:
        doc = wiki.fetch(title)
        if doc.revision_id is None:
            raise AcquisitionError("The article has no pinnable revision")
        query = urlencode(
            {
                "action": "parse",
                "oldid": doc.revision_id,
                "prop": "text|sections|revid",
                "disableeditsection": 1,
                "format": "json",
                "formatversion": 2,
                "maxlag": 5,
            }
        )
        payload = request_json(
            Request(
                f"{API}?{query}",
                headers={"User-Agent": wiki.user_agent, "Accept": "application/json"},
            ),
            wiki.timeout,
            wiki.retries,
        ).get("parse")
        if (
            not isinstance(payload, dict)
            or payload.get("revid") != doc.revision_id
            or str(payload.get("pageid")) != doc.document_id.rsplit(":", 1)[-1]
            or not isinstance(payload.get("text"), str)
        ):
            raise AcquisitionError("The parse response did not confirm the pinned article revision")
        parser = ArticleText()
        parser.feed(payload["text"])
        parser.close()
        sections = []
        for path, paragraphs in parser.sections.items():
            content = normalize_text("\n\n".join(paragraphs))
            scope, evidence = coverage(content)
            sections.append(
                {
                    "section_path": path,
                    "text": content,
                    "content_hash": sha256(content),
                    "continuity_hint": scope,
                    "continuity_evidence": evidence,
                }
            )
        if not sections:
            raise AcquisitionError("The pinned article had no usable prose")
        record = asdict(doc)
        del record["text"], record["content_hash"]
        record["attribution"] = (
            "English Wikipedia contributors. Revision-pinned prose; HTML, references, and "
            "non-prose elements removed."
        )
        articles.append({**record, "sections": sections})
    entities = fetch_entities({item["title"] for item in articles}, contact, 10, 0)
    return {
        "schema_version": 1,
        "articles": articles,
        "wikidata": {key: asdict(value) for key, value in entities.items()},
    }


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--contact", default=os.getenv("HERBIE_WIKIMEDIA_CONTACT", ""))
    cli.add_argument("--output", type=Path, default=Path("data/venom-staging-v1.json"))
    packs = cli.add_mutually_exclusive_group()
    packs.add_argument(
        "--expand", action="store_true", help="Stage the adjacent film and comics pack"
    )
    packs.add_argument("--symbiotes", action="store_true", help="Stage hosts, Knull and storylines")
    args = cli.parse_args()
    contact = args.contact.strip()
    if not contact or not contact.isascii() or not contact.isprintable():
        cli.error("Supply an ASCII email or URL contact for Wikimedia")
    try:
        if args.expand and args.output == Path("data/venom-staging-v1.json"):
            args.output = Path("data/venom-expansion-v1.json")
        if args.symbiotes and args.output == Path("data/venom-staging-v1.json"):
            args.output = Path("data/venom-symbiotes-v1.json")
        pack = collect(
            contact, SYMBIOTES if args.symbiotes else EXPANSION if args.expand else TITLES
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=args.output.parent, delete=False
            ) as handle:
                temp = Path(handle.name)
                json.dump(pack, handle, ensure_ascii=False, indent=2)
            temp.replace(args.output)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    except (AcquisitionError, OSError) as exc:
        cli.exit(1, f"Staging failed: {exc}\n")
    print(f"Staged {len(pack['articles'])} articles and {len(pack['wikidata'])} Wikidata matches.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
