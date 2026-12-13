"""Normalize and rank visual search metadata. Only provider APIs are fetched."""

import ipaddress
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from time import monotonic, time
from urllib.parse import unquote, urlsplit, urlunsplit

import httpx

from herbie.conversation import APPLICATION_ID, SCHEMA_VERSION
from herbie.records import sha256

FIELDS = {
    "serpkite": ("results", "image_url", "thumbnail_url", "image_width", "image_height"),
    "serper": ("images", "imageUrl", "thumbnailUrl", "imageWidth", "imageHeight"),
    "serpapi": ("images_results", "original", "thumbnail", "original_width", "original_height"),
}
TTL = 3600


def public_url(value):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\s\\]", value):
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if (
            parts.scheme != "https"
            or not host
            or "." not in host
            or parts.username is not None
            or parts.port not in (None, 443)
            or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid"))
        ):
            return None
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if re.fullmatch(r"[a-zA-Z0-9.-]+", host) and re.search(r"\.[A-Za-z]{2,}$", host):
                if re.search(r"(?i)(api[_-]?key|access[_-]?token|skt_live_)", unquote(parts.path)):
                    return None
                if re.search(
                    r"(?i)(api[_-]?key|access[_-]?token|skt_live_|authorization|signature|credential)",
                    unquote(parts.query),
                ):
                    return None

                return urlunsplit(
                    ("https", host, parts.path or "/", parts.query, "")
                )
    except ValueError:
        pass
    return None


def positive(value):
    return value if type(value) is int and 0 < value <= 32768 else None


@dataclass(frozen=True)
class VisualSubject:
    name: str
    entity_id: str | None = None
    continuity: str | None = None
    media_type: str = "artwork"
    detail: str = ""

    @property
    def query(self):
        scope = {"marvel_comics": "Marvel Comics", "mcu": "Marvel MCU"}.get(
            self.continuity, "Marvel"
        )
        if self.continuity and self.continuity.startswith("Earth-"):
            scope = self.continuity
        return " ".join(x for x in (self.name, scope, self.detail, self.media_type) if x)


@dataclass(frozen=True)
class Candidate:
    provider: str
    engine: str | None
    query: str
    title: str
    source_domain: str
    source_page_url: str
    image_url: str | None
    thumbnail_url: str | None
    width: int | None
    height: int | None
    position: int | None
    entity_id: str | None
    continuity: str | None
    media_type: str
    rights_status: str = "unknown"
    source_label: str | None = None


def normalize_results(provider, subject, payload, secret):
    root, original, thumbnail, width, height = FIELDS[provider]
    meta = payload.get("meta")
    engine = meta.get("engine") if isinstance(meta, dict) else None
    if provider != "serpkite":
        engine = "google"
    if (
        not isinstance(engine, str)
        or not re.fullmatch(r"[a-z0-9_-]{1,24}", engine)
        or secret in engine
    ):
        engine = None
    rows = payload.get(root)
    if not isinstance(rows, list):
        raise ValueError("invalid image result list")
    candidates = []
    seen = set()
    for row in rows[:30]:
        if not isinstance(row, dict):
            continue
        title = row.get("title")
        if not isinstance(title, str) or secret in title:
            continue

        def location(field, row=row):
            value = row.get(field)
            return (
                public_url(value)
                if isinstance(value, str) and secret not in unquote(value)
                else None
            )

        page = location("link")
        image = location(original)
        thumb = location(thumbnail)
        # A source page may contain several useful original images. Deduplicate
        # the actual asset URL, not every result that links to the same page.
        if not page or not image or image in seen:
            continue
        seen.add(image)
        candidates.append(
            Candidate(
                provider,
                engine,
                subject.query,
                title.strip()[:240],
                urlsplit(page).hostname,
                page,
                image,
                thumb,
                positive(row.get(width)),
                positive(row.get(height)),
                positive(row.get("position")),
                subject.entity_id,
                subject.continuity,
                subject.media_type,
                source_label=(
                    row["source"][:120]
                    if isinstance(row.get("source"), str) and secret not in row["source"]
                    else None
                ),
            )
        )
    return candidates, engine


def request_candidates(client, provider, key, subject):
    query = subject.query
    if provider == "serpkite":
        response = client.post(
            "https://api.serpkite.com/v1/images",
            headers={
                "Authorization": f"Bearer {key}",
            },
            json={"q": query, "engine": "auto", "country": "us", "language": "en"},
        )
    elif provider == "serper":
        response = client.post(
            "https://google.serper.dev/images",
            headers={"X-API-KEY": key},
            json={"q": query, "gl": "us", "hl": "en"},
        )
    else:
        response = client.get(
            "https://serpapi.com/search.json",
            params={
                "q": query,
                "engine": "google_images",
                "api_key": key,
                "gl": "us",
                "hl": "en",
            },
        )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or body.get("error"):
        raise ValueError("image provider declined the search")
    candidates, engine = normalize_results(provider, subject, body, key)
    return candidates, {
        "engine": engine,
        "credits_used": credit(
            response.headers.get("X-Credits-Used")
            if provider == "serpkite"
            else body.get("credits")
            if provider == "serper"
            else None
        ),
        "credits_remaining": credit(response.headers.get("X-Credits-Remaining"))
        if provider == "serpkite"
        else None,
    }


def credit(value):
    return (
        str(value)
        if type(value) in (str, int, float) and re.fullmatch(r"\d{1,12}(?:\.\d{1,6})?", str(value))
        else None
    )


def rank(candidate, subject):
    title = candidate.title.casefold()
    name = subject.name.casefold()
    if not re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", title):
        return None
    if subject.continuity == "marvel_comics" and re.search(
        r"\b(mcu|marvel cinematic universe|cosplay|fantastic four: first steps)\b", title
    ):
        return None
    if subject.continuity == "mcu" and re.search(r"\b(comic book|marvel comics)\b", title):
        return None
    if subject.continuity and subject.continuity.startswith("Earth-"):
        universe = subject.continuity.casefold().replace("-", "[- _]?")
        if not re.search(universe, title + " " + candidate.source_page_url.casefold()):
            return None
    armor = re.search(r"\bmark\s*(\d+)\b", subject.detail, re.I)
    if armor and not re.search(r"\b(?:mark|mk)[ -]*" + armor[1] + r"\b", title):
        return None
    year = re.search(r"\b(19\d{2}|20\d{2})\b", subject.detail)
    if year and year[1] not in title and "/" + year[1] + "/" not in candidate.source_page_url:
        return None
    score = 35 + (
        25
        if armor
        or year
        or subject.continuity
        and subject.continuity == "mcu"
        and "mcu" in title
        or subject.continuity == "marvel_comics"
        and "comics" in title
        else 0
    )
    if subject.media_type == "comic cover":
        if not re.search(r"cover|comic|(?:#|issue )\d", title):
            return None
        score += 15
    if candidate.source_domain == "marvel.com" or candidate.source_domain.endswith(".marvel.com"):
        score += 15
    if candidate.width and candidate.height and min(candidate.width, candidate.height) >= 300:
        if 0.45 <= candidate.width / candidate.height <= 2.5:
            score += 10
    score += max(0, 6 - (candidate.position or 6))
    if re.search(r"\b(buy|shop|product listing|for sale|marketplace|ebay|etsy)\b", title):
        score -= 45
    if re.search(r"\b(figure|funko|statue|toy|merch|collectible)\b", title):
        score += 15 if subject.media_type == "action figure" else -45
    if subject.media_type == "artwork" and re.search(
        r"\b(poster|movie poster|wallpaper|thumbnail|trailer|video|screenshot)\b", title
    ):
        score -= 30
    if candidate.source_domain.endswith(("youtube.com", "youtu.be", "vimeo.com")):
        score -= 35
    if candidate.source_domain.endswith(("marvel.com", "marvel.comics.com")):
        score += 15
    elif candidate.source_domain.endswith(("wikimedia.org", "wikipedia.org")):
        score += 5
    if candidate.source_domain.endswith(("pinterest.com", "reddit.com", "instagram.com")):
        score -= 15
    return score


def search(provider, key, subject, database: Path, cache_enabled, event, make_client=httpx.Client):
    started = monotonic()
    cache_key = sha256(
    json.dumps(
        ["v2", provider, asdict(subject), subject.query],
        sort_keys=True,
    )
)
    outcome = "failure"
    details = {}
    candidates = []
    attempted = False
    try:
        if cache_enabled:
            candidates = cache(database, cache_key) or []
            if candidates:
                outcome = "cache_hit"
                details["engine"] = candidates[0].engine
                return candidates
        attempted = True
        with make_client(timeout=httpx.Timeout(4, connect=2), follow_redirects=False) as client:
            candidates, details = request_candidates(client, provider, key, subject)
        outcome = "success"
        if cache_enabled and candidates:
            cache(database, cache_key, candidates)
        return candidates
    except httpx.HTTPStatusError as exc:
        outcome = {401: "authentication", 403: "authentication", 402: "billing", 429: "quota"}.get(
            exc.response.status_code, "http_error"
        )
        details["http_status"] = exc.response.status_code
        if provider == "serpkite":
            details["credits_used"] = credit(exc.response.headers.get("X-Credits-Used"))
            details["credits_remaining"] = credit(exc.response.headers.get("X-Credits-Remaining"))
        return []
    except (httpx.HTTPError, ValueError, TypeError):
        return []
    finally:
        event(
            "images",
            outcome,
            image_provider=provider,
            attempted=attempted,
            latency_ms=round(1000 * (monotonic() - started)),
            candidates=len(candidates),
            **details,
        )


def cache(path, key, candidates=None):
    try:
        with (
            closing(
                sqlite3.connect(f"{path.resolve().as_uri()}?mode=rw", uri=True, timeout=0.25)
            ) as db,
            db,
        ):
            if (
                db.execute("PRAGMA application_id").fetchone()[0],
                db.execute("PRAGMA user_version").fetchone()[0],
            ) != (APPLICATION_ID, SCHEMA_VERSION):
                return None
            db.execute("""CREATE TABLE IF NOT EXISTS visual_search_cache (
                cache_key TEXT PRIMARY KEY, expires REAL NOT NULL, records TEXT NOT NULL
            )""")
            if candidates is not None:
                db.execute("DELETE FROM visual_search_cache WHERE expires <= ?", (time(),))
                db.execute(
                    "INSERT OR REPLACE INTO visual_search_cache VALUES (?, ?, ?)",
                    (key, time() + TTL, json.dumps([asdict(item) for item in candidates])),
                )
                return None
            row = db.execute(
                "SELECT records FROM visual_search_cache WHERE cache_key = ? AND expires > ?",
                (key, time()),
            ).fetchone()
            return [Candidate(**record) for record in json.loads(row[0])] if row else None
    except (sqlite3.Error, ValueError, TypeError):
        return None
