"""Resolve optional illustrations from free Wikimedia Commons file records."""

import re
from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
from html import unescape
from threading import BoundedSemaphore
from time import time
from urllib.parse import urlsplit

import httpx

from herbie.assistant_response import AssistantResponse, EditorialImage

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


def discover(subjects: list[str], contact: str):
    tasks = {}
    for title in subjects[:3]:
        if not _slots.acquire(blocking=False):
            break
        future = _pool.submit(article_image, title, contact)
        future.add_done_callback(lambda _: _slots.release())
        tasks[title] = future
    return tasks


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


def plan_images(question, mentions, scope, history, contact):
    if scope or not re.search(
        r"\b(explore|compare|comparison|different|versus|vs|deep dive|rabbit hole|profile|"
        r"tell me about|story of|history of|introduction|introduce|tragedy|origins?)\b",
        question,
        re.I,
    ):
        return {}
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
    titles = [
        name
        for name in PEOPLE
        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", question, re.I)
    ]
    if not titles:
        for mention in mentions:
            if mention.status != "resolved" or len(mention.candidates) != 1:
                continue
            title = mention.candidates[0].title
            # A host alias may identify a different visual subject.
            if mention.name.casefold() in title.casefold():
                titles.append(title)
    return discover([t for t in dict.fromkeys(titles) if t not in recent], contact)


def select_images(tasks, answer, seconds):
    if not tasks:
        return []
    done, _ = wait(tasks.values(), timeout=min(0.35, max(0, seconds - 1)))
    selected = []
    for title, future in tasks.items():
        if future not in done or future.cancelled() or future.exception():
            continue
        image = future.result()
        subject = title.split(" (")[0].casefold()
        if image and subject in answer.casefold() and image not in selected:
            selected.append(image)
    return selected if len(tasks) == 1 or len(selected) > 1 else []
