"""Low-volume English Wikipedia acquisition via the MediaWiki Action API."""

import hashlib
import json
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://en.wikipedia.org/w/api.php"
LICENSE = "CC BY-SA 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
MAX_RESPONSE = 2 * 1024 * 1024
MAX_RETRY_WAIT = 30


class AcquisitionError(Exception):
    def __init__(self, message: str, *, stop_batch: bool = False):
        super().__init__(message)
        self.stop_batch = stop_batch


@dataclass(frozen=True)
class Document:
    document_id: str
    title: str
    source_url: str
    revision_id: int | None
    revision_url: str | None
    source_type: str
    license: str
    license_url: str
    attribution: str
    attribution_url: str
    retrieved_at: str
    text: str
    content_hash: str


def retry_delay(header: str | None, attempt: int) -> float:
    if header:
        if header.isascii() and header.isdecimal() and len(header) <= 10:
            return int(header)
        if header.isascii() and header.isdecimal():
            return MAX_RETRY_WAIT + 1
        try:
            return max(0, (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            pass
    return 5 * 2**attempt


class WikipediaClient:
    def __init__(self, contact: str, timeout: float = 10, retries: int = 2):
        self.user_agent = f"HERBIE/0.1 ({contact})"
        self.timeout = timeout
        self.retries = retries

    def fetch(self, title: str) -> Document:
        query = urlencode(
            {
                "action": "query",
                "format": "json",
                "formatversion": 2,
                "prop": "extracts|info|pageprops",
                "explaintext": 1,
                "exintro": 1,
                "ppprop": "disambiguation",
                "redirects": 1,
                "maxlag": 5,
                "titles": title,
            }
        )
        request = Request(
            f"{API}?{query}",
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
        )
        for attempt in range(self.retries + 1):
            retry_after = None
            stop_batch = False
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    raw = response.read(MAX_RESPONSE + 1)
                    retry_after = response.headers.get("Retry-After")
                if len(raw) > MAX_RESPONSE:
                    raise AcquisitionError("API response exceeds the size limit")
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise AcquisitionError("Malformed API response")
                if "error" not in payload:
                    return self._document(payload)
                error = payload["error"]
                code = error.get("code") if isinstance(error, dict) else None
                if code not in ("maxlag", "ratelimited"):
                    raise AcquisitionError(f"MediaWiki API error: {code!r}")
                failure = f"MediaWiki API error: {code}"
                stop_batch = True
            except HTTPError as exc:
                status = exc.code
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                exc.close()
                if status not in (429, 500, 502, 503, 504):
                    raise AcquisitionError(
                        f"HTTP {status}", stop_batch=status in (401, 403)
                    ) from exc
                failure = f"HTTP {status}"
                stop_batch = status in (429, 503)
            except (HTTPException, OSError) as exc:
                reason = exc.reason if isinstance(exc, URLError) else exc
                if isinstance(reason, socket.gaierror):
                    raise AcquisitionError(
                        "Network failure: DNS resolution failed", stop_batch=True
                    ) from exc
                failure = (
                    "HTTP request timed out"
                    if isinstance(reason, TimeoutError)
                    else f"Network failure ({type(reason).__name__})"
                )
            except (ValueError, RecursionError) as exc:
                raise AcquisitionError("Malformed JSON response") from exc

            if attempt == self.retries:
                raise AcquisitionError(failure, stop_batch=stop_batch or bool(retry_after))
            delay = retry_delay(retry_after, attempt)
            if delay > MAX_RETRY_WAIT:
                raise AcquisitionError(
                    f"{failure}; server requested a wait beyond {MAX_RETRY_WAIT}s",
                    stop_batch=True,
                )
            sleep(delay)
        raise AssertionError("Retry count must be non-negative")

    @staticmethod
    def _document(payload: dict) -> Document:
        query = payload.get("query")
        pages = query.get("pages") if isinstance(query, dict) else None
        if not isinstance(pages, list) or len(pages) != 1 or not isinstance(pages[0], dict):
            raise AcquisitionError("Malformed API response: expected one page")
        page = pages[0]
        if page.get("missing") or page.get("invalid"):
            raise AcquisitionError("Article missing or title invalid")
        pageprops = page.get("pageprops", {})
        if isinstance(pageprops, dict) and "disambiguation" in pageprops:
            raise AcquisitionError("Title resolves to a disambiguation page")
        title, page_id, extract = page.get("title"), page.get("pageid"), page.get("extract")
        if (
            type(page_id) is not int
            or page_id < 1
            or page.get("ns") != 0
            or not isinstance(title, str)
            or not title.strip()
        ):
            raise AcquisitionError("Missing required article identity metadata")
        if not isinstance(extract, str) or not extract.strip():
            raise AcquisitionError("Article has no usable text")
        content = extract.strip()
        revision = page.get("lastrevid")
        revision = revision if type(revision) is int and revision > 0 else None
        base = "https://en.wikipedia.org/"
        source_url = f"{base}?curid={page_id}"
        revision_url = f"{base}w/index.php?oldid={revision}" if revision else None
        return Document(
            document_id=f"en.wikipedia.org:{page_id}",
            title=title,
            source_url=source_url,
            revision_id=revision,
            revision_url=revision_url,
            source_type="wikipedia_article",
            license=LICENSE,
            license_url=LICENSE_URL,
            attribution="English Wikipedia contributors. Plain-text lead extract, trimmed.",
            attribution_url=revision_url or source_url,
            retrieved_at=datetime.now(UTC).isoformat(),
            text=content,
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )
