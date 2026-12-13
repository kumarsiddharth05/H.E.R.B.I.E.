"""Resolve optional illustrations from free Wikimedia Commons file records."""

import re
from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
from html import unescape
from threading import BoundedSemaphore, RLock
from time import time
from urllib.parse import urlsplit

import httpx

from herbie.assistant_response import AssistantResponse, EditorialImage
from herbie.image_search import VisualSubject, rank, search
from herbie.query_resolution import resolve

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
LICENSE = re.compile(
    r"https://creativecommons\.org/(?:licenses/by(?:-sa)?/(?:2\.0|2\.5|3\.0|4\.0)|"
    r"publicdomain/zero/1\.0)/?"
)
MIME = {"image/jpeg", "image/png", "image/webp"}


def _url(value: object, host: str, prefix: str) -> bool:
    if not isinstance(value, str) or len(value) > 2048:
        return False
    parts = urlsplit(value)
    return parts.scheme == "https" and parts.netloc == host and parts.path.startswith(prefix)


def _page(response: httpx.Response) -> dict:
    response.raise_for_status()
    (page,) = response.json()["query"]["pages"]
    return page


@lru_cache(maxsize=128)
def _lookup(title: str, user_agent: str, day: int) -> EditorialImage | None:
    with httpx.Client(headers={"User-Agent": user_agent}, timeout=3.0) as client:
        common = {"action": "query", "format": "json", "formatversion": 2}
        page = _page(
            client.get(
                WIKIPEDIA_API,
                params={
                    **common,
                    "prop": "pageimages",
                    "piprop": "name",
                    "pilicense": "free",
                    "titles": title,
                    "redirects": 1,
                },
            )
        )
        file = page.get("pageimage")
        if not isinstance(file, str) or not file or len(file) > 255:
            return None
        subject = re.sub(r"\W+", "", title.split(" (")[0].casefold())
        if not subject or subject not in re.sub(r"[\W_]+", "", file.casefold()):
            return None
        if re.search(r"logo|cosplay|signature|disambiguation", file, re.I):
            return None
        record = _page(
            client.get(
                COMMONS_API,
                params={
                    **common,
                    "prop": "imageinfo",
                    "iiprop": "url|mime|size|extmetadata",
                    "iiurlwidth": 600,
                    "titles": f"File:{file}",
                    "iimetadataversion": "latest",
                },
            )
        )
        if not record.get("imageinfo"):
            return None
        info = record["imageinfo"][0]
        metadata = info["extmetadata"]
        source, thumbnail = info.get("descriptionurl"), info.get("thumburl")
        license_url = metadata.get("LicenseUrl", {}).get("value", "")
        if (
            info.get("mime") not in MIME
            or not _url(source, "commons.wikimedia.org", "/wiki/File:")
            or not any(
                _url(thumbnail, host, "/wikipedia/commons/")
                for host in ("upload.wikimedia.org", "thumb.wikimedia.org")
            )
            or info.get("size", 0) > 20_000_000
            or info.get("thumbwidth", 600) > 1200
            or info.get("thumbheight", 600) > 1800
            or not LICENSE.fullmatch(license_url)
            or metadata.get("Restrictions", {}).get("value")
        ):
            return None
        entries = []
        for field in ("Attribution", "Artist", "Credit"):
            raw = metadata.get(field, {}).get("value", "")
            plain = " ".join(unescape(re.sub(r"<[^>]+>", " ", raw)).split())
            if plain and plain not in entries:
                entries.append(plain[:240])
        if not entries:
            return None
        return EditorialImage(
            asset_id=f"commons:{file}",
            entity=title,
            width=info.get("thumbwidth"),
            height=info.get("thumbheight"),
            media_type=info["mime"],
            url=thumbnail,
            source_url=source,
            caption=title,
            attribution=" · ".join(entries),
            license=metadata["LicenseShortName"]["value"],
            license_url=license_url,
        )


def article_image(title: str, contact: str = "") -> EditorialImage | None:
    """Keep media lookup independent from the answer, with a one-day process cache."""
    agent = f"HERBIE/3 (Marvel reference workspace; {contact or 'Wikimedia illustration lookup'})"
    try:
        return _lookup(title, agent, int(time() // 86_400))
    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
        return None


# Discovery is optional. Bound the queue even when the metadata service stalls.
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="commons")
_slots = BoundedSemaphore(6)
_inflight = {}
_lock = RLock()


def submit_lookup(identity, lookup, *args):
    with _lock:
        if identity in _inflight:
            return _inflight[identity], True
        if not _slots.acquire(blocking=False):
            return None, False
        future = _pool.submit(lookup, *args)
        _inflight[identity] = future

        def release(_future):
            with _lock:
                _inflight.pop(identity, None)
                _slots.release()

        future.add_done_callback(release)
        return future, False


def discover(subjects: list[str], contact: str):
    tasks = {}
    for title in subjects[:3]:
        future, _ = submit_lookup(("wikimedia", title, contact), article_image, title, contact)
        if future is not None:
            tasks[title] = future
    return tasks


def known_people(question: str):
    """Return only curated public-figure names explicitly present in the query."""
    return [
        (name, VisualSubject(name, continuity="real"))
        for name in PEOPLE
        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", question, re.I)
    ]


# People are outside the fictional-entity registry. Only known public titles
# may be sent to Wikimedia, never a raw user query.
PEOPLE = (
    "Stan Lee",
    "Jack Kirby",
    "Steve Ditko",
    "Chris Hemsworth",
    "Tom Holland",
    "Robert Downey Jr.",
    "Hugh Jackman",
    "Scarlett Johansson",
    "Brie Larson",
    "Benedict Cumberbatch",
    "Samuel L. Jackson",
    "Elizabeth Olsen",
    "Mark Ruffalo",
)


VISUAL = re.compile(
    r"\b(explore|compare|comparison|different|versus|vs|deep dive|rabbit hole|profile|"
    r"tell me about|story of|history of|introduc(?:e|tion)|tragedy|origins?|"
    r"show me|image|illustration|artwork|cover|(?:what .* look like)|"
    r"who is|armor|costume|mark [0-9]+|action figure)\b",
    re.I,
)
EXPLICIT_VISUAL = re.compile(r"\b(show me|image|illustration|artwork|cover|look like)\b", re.I)
PROPER_NAME = r"[A-Z][a-zA-Z'’-]+(?:[ -][A-Z][a-zA-Z'’-]+){0,3}"


def visual_subjects(question, mentions, scope, names, history, answer=""):
    if not VISUAL.search(question):
        return []
    if not mentions and re.search(r"\b(he|his|she|her|their|that|it)\b", question, re.I):
        for message in reversed(history):
            if message.role == "user" and (previous := resolve(message.text, names)):
                mentions = previous
                scope = scope or message.continuity
                break
    medium = scope if isinstance(scope, str) else scope[0] if scope and len(scope) == 1 else None
    detail = re.search(r"\b(?:Mark\s+\d{1,3}|(?:19|20)\d\d|Earth[- ]\d{1,7})\b", question, re.I)
    material = (
        "comic cover"
        if re.search(r"\b(cover|issue)\b", question, re.I)
        else (
            "action figure"
            if re.search(r"\b(action figure|figurine)\b", question, re.I)
            else "artwork"
        )
    )
    if detail and detail[0].lower().startswith("mark") and not medium:
        medium = "mcu"
    subjects = []
    for mention in mentions:
        # Origin qualifiers such as year and adaptation can disambiguate identical titles.
        candidates = [
            item
            for item in mention.candidates
            if medium not in {"mcu", "marvel_comics"}
            or item.source_coverage in {medium, "mixed", "real"}
        ]
        if len(candidates) > 1 and detail and detail[0].isdigit():
            candidates = [item for item in candidates if detail[0] in item.title]
        if not candidates and len(mention.candidates) == 1 and medium:
            # A known name can refer to an unregistered version in the requested continuity.
            title = mention.candidates[0].title.split(" (", 1)[0]
            subjects.append(
                (
                    title,
                    VisualSubject(
                        title,
                        continuity=medium,
                        media_type=material,
                        detail=detail[0] if detail else "",
                    ),
                )
            )
            continue
        if len(candidates) != 1 or mention.status == "qualified_unresolved":
            continue
        item = candidates[0]
        name = item.title.split(" (", 1)[0]
        if "secret wars" in name.casefold():
            name = "Secret Wars"
            if detail and detail[0].isdigit():
                material = "comic cover"
        subjects.append(
            (
                item.title,
                VisualSubject(
                    name,
                    item.entity_id,
                    medium or item.source_coverage,
                    material,
                    detail[0] if detail else "",
                ),
            )
        )
    named = {subject.name.casefold() for _, subject in subjects}
    for name in PEOPLE:
        if name.casefold() not in named and re.search(
            r"(?<!\w)" + re.escape(name) + r"(?!\w)", question, re.I
        ):
            subjects.append((name, VisualSubject(name, continuity="real")))
    if not subjects and not mentions and EXPLICIT_VISUAL.search(question):
        match = re.search(r"\b(?:of|about|show me)\s+(" + PROPER_NAME + r")(?=[?.!,]|$)", question)
        if not match and answer:
            match = re.match(
                r"^\s*(?:#{1,3}\s+|\*\*)(" + PROPER_NAME + r")(?:\*\*|[.!:\n])", answer
            )
        if match:
            name = match[1]
            subjects.append((name, VisualSubject(name, continuity=medium, media_type=material)))
    return subjects


def external_image(provider, key, subject, database, cache_enabled, event):
    results = search(provider, key, subject, database, cache_enabled, event)
    ranked = sorted(
        ((score, item) for item in results if (score := rank(item, subject)) is not None),
        key=lambda pair: -pair[0],
    )
    if not ranked or ranked[0][0] < 35:
        return None
    score, selected = ranked[0]
    event(
        "images",
        "reference_selected",
        image_provider=provider,
        score=score,
        source_domain=selected.source_domain,
        rights_status=selected.rights_status,
    )
    return EditorialImage(
        entity=subject.name,
        continuity=subject.continuity,
        provider=provider,
        rights_status="unknown",
        url="",
        source_url=selected.source_page_url,
        caption=selected.title,
        attribution=selected.source_domain,
        license="",
        license_url="",
        width=selected.width,
        height=selected.height,
        media_type=selected.media_type,
        source_domain=selected.source_domain,
        source_label=selected.source_label,
        match_score=score,
    )


def plan_images(
    question,
    mentions,
    scope,
    history,
    contact,
    *,
    names=None,
    env=None,
    provider="wikimedia",
    database=None,
    event=None,
    answer="",
    prepared_subjects=None,
):
    names, env = names or {}, env or {}
    recent = set()
    for item in history[-8:]:
        if item.response_json:
            saved = AssistantResponse.model_validate_json(item.response_json).v2
            if saved:
                recent.update(image.entity for image in saved.illustrations)
                if saved.illustration:
                    recent.add(
                        saved.illustration.entity or saved.illustration.caption.split(" · ")[0]
                    )
    prepared = prepared_subjects
    if prepared is None:
        prepared = visual_subjects(question, mentions, scope, names, history, answer)
    elif not prepared and EXPLICIT_VISUAL.search(question):
        prepared = visual_subjects(question, mentions, scope, names, history, answer)
    elif prepared is not None:
        known = {subject.name.casefold() for _, subject in prepared}
        prepared = [
            *prepared,
            *(item for item in known_people(question) if item[1].name.casefold() not in known),
        ]
    subjects = {
        subject: title
        for title, subject in prepared
        if title not in recent and subject.name not in recent
    }
    tasks = {}
    key = env.get(f"{provider.upper()}_API_KEY", "").strip()
    cache_enabled = provider == "serpkite" or provider in env.get(
        "HERBIE_IMAGE_CACHE_PROVIDERS", ""
    ).split(",")
    for subject, title in list(subjects.items())[:3]:
        if provider == "wikimedia" or not key or subject.continuity == "real":
            if not subject.detail and subject.media_type == "artwork":
                tasks.update(discover([title], contact))
            continue
        future, coalesced = submit_lookup(
            (str(database), provider, subject),
            external_image,
            provider,
            key,
            subject,
            database,
            cache_enabled,
            event,
        )
        if future is None:
            break
        tasks[subject.name] = future
        if coalesced:
            event("images", "coalesced", image_provider=provider, attempted=False)
    return tasks


def select_images(tasks, answer, seconds, question=""):
    if not tasks:
        return []
    done, _ = wait(tasks.values(), timeout=max(0, seconds))
    selected = []
    seen_assets = set()
    for title, future in tasks.items():
        if future not in done or future.cancelled() or future.exception():
            continue
        image = future.result()
        subject = title.split(" (")[0].casefold()
        matched = subject in answer.casefold() or (
            EXPLICIT_VISUAL.search(question) and subject in question.casefold()
        )
        asset = image.asset_id or image.url or image.source_url if image else None
        if image and matched and asset not in seen_assets:
            selected.append(image)
            seen_assets.add(asset)
    return selected
