"""Bounded official Wikidata lookups for exact English Wikipedia sitelinks."""

import re
from urllib.parse import urlencode
from urllib.request import Request

from herbie.records import WikidataIdentity
from herbie.wikipedia import AcquisitionError, request_json

API = "https://www.wikidata.org/w/api.php"
QID = re.compile(r"Q[1-9][0-9]*")
MAX_TITLES = 15


def item_id(value: object) -> bool:
    return isinstance(value, str) and bool(QID.fullmatch(value))


def aliases_of(record: dict) -> tuple[str, ...]:
    aliases = record.get("aliases", {}).get("en", [])
    return tuple(
        sorted(
            {entry["value"].strip() for entry in aliases if entry["value"].strip()},
            key=lambda value: (value.casefold(), value),
        )
    )


def types_of(record: dict) -> tuple[str, ...]:
    identities = set()
    for claim in record.get("claims", {}).get("P31", []):
        if claim.get("rank") == "deprecated":
            continue
        snak = claim["mainsnak"]
        if snak["snaktype"] != "value":
            continue
        value = snak["datavalue"]["value"]["id"]
        if not item_id(value):
            raise ValueError("invalid instance-of item")
        identities.add(value)
    return tuple(sorted(identities))


def parse_entities(response: dict, titles: set[str]) -> dict[str, WikidataIdentity]:
    entities = response.get("entities")
    if not isinstance(entities, dict):
        raise AcquisitionError("Malformed Wikidata response: expected an entities object")
    matched: dict[str, WikidataIdentity] = {}
    try:
        for record in entities.values():
            if not isinstance(record, dict):
                raise ValueError("expected an entity object")
            if "missing" in record:
                continue
            title = record.get("sitelinks", {}).get("enwiki", {}).get("title")
            if title not in titles:
                continue
            qid = record["id"]
            if not item_id(qid) or title in matched:
                raise ValueError("invalid QID or multiple exact sitelinks")
            revision = record.get("lastrevid")
            if revision is not None and (type(revision) is not int or revision < 1):
                raise ValueError("invalid Wikidata revision")
            label = record.get("labels", {}).get("en", {}).get("value")
            if label is not None and (not isinstance(label, str) or not label.strip()):
                raise ValueError("invalid English label")
            matched[title] = WikidataIdentity(
                qid=qid,
                revision_id=revision,
                canonical_url=f"https://www.wikidata.org/wiki/{qid}",
                wikipedia_title=title,
                label=label,
                aliases=aliases_of(record),
                instance_of=types_of(record),
            )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise AcquisitionError("Malformed Wikidata entity data") from exc
    return matched


def fetch_entities(
    titles: set[str], contact: str, timeout: float, retries: int
) -> dict[str, WikidataIdentity]:
    if not 0 < len(titles) <= MAX_TITLES or any("|" in title for title in titles):
        raise ValueError("supply 1–15 Wikipedia titles without a pipe for Wikidata lookup")
    query = urlencode(
        {
            "action": "wbgetentities",
            "format": "json",
            "sites": "enwiki",
            "titles": "|".join(sorted(titles)),
            "props": "info|sitelinks|labels|aliases|claims",
            "sitefilter": "enwiki",
            "languages": "en",
            "maxlag": 5,
        }
    )
    request = Request(
        f"{API}?{query}",
        headers={"User-Agent": f"HERBIE/0.1 ({contact})", "Accept": "application/json"},
    )
    return parse_entities(request_json(request, timeout, retries), titles)
