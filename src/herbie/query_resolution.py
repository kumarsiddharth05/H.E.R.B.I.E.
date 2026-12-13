"""Resolve registry names and explicit continuity signals without model inference."""

import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from herbie.index_corpus import corpus_id
from herbie.ingestion import APPLICATION_ID, DATABASE_VERSION

WORDS = re.compile(r"[^\W_]+")
UNIVERSE = re.compile(r"\bEarth[\s\-–—‑]*(\d{1,7}[A-Za-z]?)\b", re.IGNORECASE)
MEDIUM = {
    "mcu": re.compile(r"\b(?:MCU|Marvel Cinematic Universe)\b", re.IGNORECASE),
    "marvel_comics": re.compile(r"\b(?:Marvel Comics|(?:the|in) comics)\b", re.IGNORECASE),
    "other_adaptation": re.compile(
        r"\b(?:Sam Raimi[’']s Spider-Man trilogy|Sony[’']s Spider-Man Universe|"
        r"Insomniac Games[’'] Spider-Man)\b",
        re.IGNORECASE,
    ),
}
VARIANT_PREFIXES = {"ultimate", "superior"}


@dataclass(frozen=True)
class Identity:
    entity_id: str
    title: str
    kind: str
    source_coverage: str
    wikidata_id: str | None = None


@dataclass(frozen=True)
class Mention:
    name: str
    status: str
    candidates: tuple[Identity, ...]


@dataclass(frozen=True)
class Continuity:
    media: tuple[str, ...]
    universes: tuple[str, ...]
    status: str
    explicit_filter: str | None


def registry(path: Path) -> tuple[str | None, dict[tuple[str, ...], tuple[Identity, ...]]]:
    names: dict[tuple[str, ...], dict[str, Identity]] = {}
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db, db:
        db.execute("BEGIN")
        (app,) = db.execute("PRAGMA application_id").fetchone()
        (version,) = db.execute("PRAGMA user_version").fetchone()
        if (app, version) != (APPLICATION_ID, DATABASE_VERSION):
            raise ValueError("unsupported H.E.R.B.I.E. registry")
        owner = corpus_id(db, create=False)
        for entity_id, record in db.execute("SELECT entity_id, record FROM entities ORDER BY 1"):
            entity = json.loads(record)
            identity = Identity(
                entity_id, entity["title"], entity["kind"], entity["source_coverage"]
            )
            title = entity["title"]
            base = re.sub(r"\s+\([^()]+\)$", "", title)
            for name in (title, base, *entity["aliases"]):
                key = tuple(WORDS.findall(name.casefold()))
                if key:
                    names.setdefault(key, {})[entity_id] = identity
    return owner, {key: tuple(value.values()) for key, value in names.items()}


def normalize(query: str) -> str:
    normalized = " ".join(unicodedata.normalize("NFC", query).split())
    if not normalized or len(normalized.encode()) > 8191:
        raise ValueError("query must be nonempty and within the 8191-byte input guard")
    return normalized


def marvel_records():
    path = Path(__file__).resolve().parents[2] / "data" / "marvel-entities.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def with_marvel_registry(names):
    """Augment the indexed identities with independently maintained identities."""
    records = marvel_records()
    merged = dict(names)
    aliases = {}
    for row in records:
        identity = Identity(
            row["entity_id"],
            row["wikipedia_title"],
            row["entity_type"],
            {"comics": "marvel_comics"}.get(row["continuity"], row["continuity"]),
            row["wikidata_id"],
        )
        for alias in [row["name"], *row["aliases"]]:
            key = tuple(WORDS.findall(unicodedata.normalize("NFKC", alias).casefold()))
            aliases.setdefault(key, []).append(identity)
    merged.update({key: tuple(dict.fromkeys(values)) for key, values in aliases.items()})
    return merged


def resolve(query: str, names: dict[tuple[str, ...], tuple[Identity, ...]]) -> tuple[Mention, ...]:
    query = unicodedata.normalize("NFKC", query)
    words = list(WORDS.finditer(query))
    folded = [word.group().casefold() for word in words]
    maximum = max(map(len, names), default=0)
    index = 0
    mentions = []
    while index < len(words):
        for end in range(min(len(words), index + maximum), index, -1):
            candidates = names.get(tuple(folded[index:end]))
            if candidates:
                start = index
                finish = end
                status = "resolved" if len(candidates) == 1 else "ambiguous"
                if index and folded[index - 1] in VARIANT_PREFIXES:
                    start = index - 1
                    status = "qualified_unresolved"
                if end < len(folded) and folded[end] == "2099":
                    finish = end + 1
                    status = "qualified_unresolved"
                name = query[words[start].start() : words[finish - 1].end()]
                mentions.append(Mention(name, status, candidates))
                index = finish
                break
        else:
            index += 1
    return tuple(mentions)


def continuity(query: str, requested: str | None) -> Continuity:
    media = tuple(name for name, pattern in MEDIUM.items() if pattern.search(query))
    universes = tuple(dict.fromkeys(f"Earth-{match.upper()}" for match in UNIVERSE.findall(query)))
    requested_universe = UNIVERSE.fullmatch(requested) if requested else None
    if requested is not None and requested_universe is None and requested not in MEDIUM:
        raise ValueError("choose mcu, marvel_comics, other_adaptation, or Earth-<number>")
    if requested_universe:
        universe = f"Earth-{requested_universe[1].upper()}"
        universes = tuple(dict.fromkeys((*universes, universe)))
        requested = universe
    if len(media) > 1 or len(universes) > 1:
        status = "multiple"
    elif universes:
        status = "universe_unverified"
    elif media or requested:
        status = "explicit"
    else:
        status = "unspecified"
    return Continuity(media, universes, status, requested)
