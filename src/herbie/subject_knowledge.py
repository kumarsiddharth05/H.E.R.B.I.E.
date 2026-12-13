"""Bounded, request-local Wikipedia evidence for dynamically discovered subjects."""
from __future__ import annotations

import hashlib
import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from herbie.retrieval import Passage

_API = 'https://en.wikipedia.org/w/api.php'
_PREFIX = 'wikipedia:en.wikipedia.org:'
_CACHE = {}
_STOP = set('tell about marvel comics what which their with from into have does explain explore character relationship'.split())


class _Article(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphs = []
        self.section = 'Lead'
        self.tag = None
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag in {'table', 'sup', 'script', 'style', 'figure'}:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag in {'p', 'h2', 'h3', 'h4'}:
            self.tag, self.parts = tag, []

    def handle_data(self, data):
        if self.tag and not self.hidden:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag != self.tag:
            return
        text = ' '.join(''.join(self.parts).split())
        if tag == 'p' and len(text) >= 100:
            if self.section.casefold() not in {'references', 'external links', 'further reading', 'see also', 'notes'}:
                self.paragraphs.append((self.section, text))
        elif tag != 'p' and text:
            self.section = text.removesuffix('[edit]').strip()
        self.tag, self.parts = None, []


def _fetch(subject, timeout):
    entity_id = subject['entity_id']
    if not entity_id.startswith(_PREFIX):
        return None
    page_id = int(entity_id.removeprefix(_PREFIX))
    if page_id <= 0:
        return None
    cached = _CACHE.get(page_id)
    if cached and time.monotonic() - cached[0] < 600:
        return cached[1]
    url = _API + '?' + urlencode({'action': 'parse', 'pageid': page_id,
        'prop': 'text|revid', 'disableeditsection': 1, 'format': 'json', 'formatversion': 2})
    request = Request(url, headers={'User-Agent': 'HERBIE/0.1 (Marvel knowledge research prototype)'})
    with urlopen(request, timeout=timeout) as response:
        raw = response.read(4_000_001)
    if len(raw) > 4_000_000:
        return None
    article = json.loads(raw)['parse']
    if article['pageid'] != page_id or article['title'] != subject['name']:
        return None
    revision = article['revid']
    if type(revision) is not int or revision <= 0:
        return None
    parser = _Article()
    parser.feed(article['text'])
    parser.close()
    result = (revision, parser.paragraphs)
    if len(_CACHE) >= 128:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[page_id] = (time.monotonic(), result)
    return result


def fetch_passages(subject, question, timeout=3.0):
    """Return at most three provenance-bearing passages; never write to the index."""
    try:
        result = _fetch(subject, timeout)
        if not result:
            return []
        revision, paragraphs = result
        if not paragraphs:
            return []
        terms = set(re.findall(r'\w{4,}', question.casefold())) - _STOP
        terms -= set(re.findall(r'\w{4,}', subject['name'].casefold()))
        def relevance(item):
            section, text = item
            return len(terms & set(re.findall(r'\w{4,}', text.casefold()))) + 2 * len(terms & set(re.findall(r'\w{4,}', section.casefold())))
        # Lead first; for broad questions prefer publication history and biography.
        lead = next((p for p in paragraphs if p[0] == 'Lead'), paragraphs[0])
        remaining = [p for p in paragraphs if p != lead]
        if terms:
            remaining.sort(key=relevance, reverse=True)
        else:
            remaining.sort(key=lambda p: any(s in p[0].casefold() for s in ('publication history', 'biography', 'powers and abilities')), reverse=True)
        selected = [lead, *remaining[:2]]
        output = []
        url = f'https://en.wikipedia.org/w/index.php?oldid={revision}'
        for rank, (section, text) in enumerate(selected, 1):
            if len(text) > 1400:
                # Avoid presenting a clipped sentence as a complete factual statement.
                prefix = text[:1400]
                ends = list(re.finditer(r'[.!?](?=\s|$)', prefix))
                if not ends:
                    continue
                text = prefix[:ends[-1].end()]
            chunk = hashlib.sha256(f"{subject['entity_id']}|{revision}|{section}|{text}".encode()).hexdigest()
            output.append(Passage(chunk_id=chunk, entity_id=subject['entity_id'], content=text,
                score=0.0, provider_rank=rank, rank=rank, continuity=subject['continuity'],
                source_url=url, revision_id=revision, provenance={
                    'title': subject['name'], 'document_id': subject['entity_id'], 'section': section,
                    'source_url': url, 'revision_id': revision, 'source_type': 'wikipedia_article',
                    'license': 'CC BY-SA 4.0', 'license_url': 'https://creativecommons.org/licenses/by-sa/4.0/',
                    'attribution': 'English Wikipedia contributors; extracted article prose.', 'attribution_url': url,
                }))
        return output
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def enrich_context(question, discovered, data, evidence, *, budget=4.0):
    """Mutate the existing prompt excerpts AND citation evidence together."""
    if not discovered or budget <= 0 or re.search(r'\b(quote|quotation)\b', question, re.I):
        return 0
    deadline = time.monotonic() + min(budget, 4.0)
    fresh = []
    for subject in discovered[:2]:
        remaining = deadline - time.monotonic()
        if remaining < 0.25:
            break
        fresh.extend(fetch_passages(subject, question, timeout=min(3.0, remaining)))
    if not fresh:
        return 0
    dynamic_ids = {s['entity_id'] for s in discovered}
    dynamic_titles = {s['name'].casefold() for s in discovered}
    local_ids = {s['entity_id'] for s in data.get('primary_entities', []) + data.get('contextual_entities', [])} - dynamic_ids
    # Unanchored vector retrieval may contain unrelated passages. When all
    # resolved subjects are new, retain only evidence attributable to them.
    if not local_ids:
        for ref, passage in list(evidence.items()):
            if passage.entity_id not in dynamic_ids and (passage.provenance.get('title') or '').casefold() not in dynamic_titles:
                del evidence[ref]
    # Keep original reference IDs and allocate new ones without collisions.
    next_id = max((int(ref[1:]) for ref in evidence if re.fullmatch(r'e\d+', ref)), default=0) + 1
    # Reserve room for live evidence while bounding combined context size.
    fresh = fresh[:4]
    while evidence and (len(evidence) + len(fresh) > 6 or sum(len(p.content) for p in evidence.values()) + sum(len(p.content) for p in fresh) > 8500):
        del evidence[next(reversed(evidence))]
    added = 0
    for passage in fresh:
        if any(p.chunk_id == passage.chunk_id for p in evidence.values()):
            continue
        evidence[f'e{next_id}'] = passage
        next_id += 1
        added += 1
    data['excerpts'] = [{'id': ref, 'text': p.content, 'continuity': p.continuity,
        'title': p.provenance.get('title'), 'section': p.provenance.get('section')}
        for ref, p in evidence.items()]
    return added
