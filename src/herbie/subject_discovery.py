"""Bounded Wikipedia identity discovery for framework presentation only."""
from __future__ import annotations

import json
import re
import time
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen

_API = "https://en.wikipedia.org/w/api.php"
_WORDS = re.compile(r"[^\W_]+")
_PROPER = re.compile(r"\b[A-Z][a-zA-Z0-9]*(?:[- ][A-Z][a-zA-Z0-9]*)*\b")
_STOP = set("I A An The Tell Explore Compare Explain Show Take What Who When Where Why How Would Could Can Is Are Does Do Give Describe Discuss Marvel Comics MCU Please In From To And Also Now About".split())
_CACHE: dict[tuple[str, str | None], tuple[float, dict | None]] = {}


def _key(value):
    return tuple(_WORDS.findall(unicodedata.normalize("NFKC", value).casefold()))


def candidates(question, names):
    result = []
    for match in _PROPER.finditer(question):
        words = match.group().split()
        while words and words[0] in _STOP:
            words.pop(0)
        while words and words[-1] in _STOP:
            words.pop()
        if not words or len(words) > 5:
            continue
        name = " ".join(words)
        key = _key(name)
        if key and key not in names and name not in result:
            result.append(name)
    return result


def lookup(name, medium, timeout=2.0):
    key = (name.casefold(), medium)
    now = time.monotonic()
    if key in _CACHE and now - _CACHE[key][0] < 600:
        return _CACHE[key][1]
    suffix = "Marvel Cinematic Universe" if medium == "mcu" else "Marvel Comics"
    url = _API + "?" + urlencode({
        "action": "query", "list": "search", "srsearch": f"{name} {suffix}",
        "srlimit": 5, "format": "json",
    })
    request = Request(url, headers={"User-Agent": "HERBIE/0.1 (Marvel knowledge research prototype)"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
        result = None
        for row in payload.get("query", {}).get("search", []):
            title = row.get("title", "")
            match = re.fullmatch(r"(.+) \((Marvel Comics|Marvel Cinematic Universe)\)", title)
            if not match or _key(match[1]) != _key(name):
                continue
            coverage = "mcu" if match[2] == "Marvel Cinematic Universe" else "marvel_comics"
            if medium in {"mcu", "marvel_comics"} and medium != coverage:
                continue
            page_id = row.get("pageid")
            if not isinstance(page_id, int) or page_id <= 0:
                continue
            result = {"entity_id": f"wikipedia:en.wikipedia.org:{page_id}",
                      "name": title, "continuity": coverage}
            break
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if len(_CACHE) >= 256:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = (now, result)
    return result


def discover_subjects(question, names, medium=None, budget=3.0):
    """Return only verified title matches, with at most two network attempts."""
    if medium not in {None, "mcu", "marvel_comics"} or budget <= 0:
        return []
    deadline = time.monotonic() + min(budget, 3.0)
    results = []
    for name in candidates(question, names)[:2]:
        remaining = deadline - time.monotonic()
        if remaining < 0.2:
            break
        row = lookup(name, medium, timeout=min(remaining, 2.0))
        if row and row not in results:
            results.append(row)
    return results
