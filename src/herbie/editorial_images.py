"""Resolve optional illustrations from free Wikimedia Commons file records."""

import re
from functools import lru_cache
from html import unescape
from time import time
from urllib.parse import urlsplit

import httpx

from herbie.assistant_response import EditorialImage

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
    with httpx.Client(headers={"User-Agent": user_agent}, timeout=1.25) as client:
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
        record = _page(
            client.get(
                COMMONS_API,
                params={
                    **common,
                    "prop": "imageinfo",
                    "iiprop": "url|mime|extmetadata",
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
            or not _url(thumbnail, "upload.wikimedia.org", "/wikipedia/commons/")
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
            url=thumbnail,
            source_url=source,
            caption=f"{title} · Wikipedia article illustration",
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
