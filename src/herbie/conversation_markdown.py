"""Turn untrusted model Markdown into provenance-bearing transcript segments."""

import re
from collections.abc import Callable, Iterable

from herbie.assistant_response import CitationResponse, Segment
from herbie.query_resolution import MEDIUM, continuity
from herbie.retrieval import Passage

LABEL = re.compile(
    r"^\[(general|sourced|speculation|conversation)(?:\|([\w -]{1,32}))?\][ \t]*(?:\n[ \t]*)?",
    re.IGNORECASE,
)
REFERENCE = r"(e-[\w-]+|e\d+|\d+|source[ _:-]+\d+)"
REF = re.compile(
    rf"\[\s*{REFERENCE}\s*\]|【\s*{REFERENCE}\s*】|［\s*{REFERENCE}\s*］", re.IGNORECASE
)
LINK = re.compile(r"!?\[([^\]\n]*)\]\(\s*[^)\n]*\)")
URL = re.compile(r"(?i)(?:https?://|www\.)[^\s<>\])]+")
REASONING = re.compile(r"<(?:think|analysis|reasoning)\b[^>]*>", re.IGNORECASE)
META_LINE = re.compile(
    r"(?im)^(\[(?:general|sourced|speculation|conversation)(?:\|[\w-]+)?\])[ \t]*\n[ \t]*\n+"
)
BLOCK = re.compile(r"\n[ \t]*\n")
SENTENCE = re.compile(r"""[.!?]["'”’)*_]*(?=\s|$)""")


FOLLOWUP = re.compile(r"(?im)^[ \t]*\[\[followup\]\][ \t]*(.*)$")


def split_followups(text: str, asked: Iterable[str]) -> tuple[str, list[str]]:
    def question_key(value: str) -> str:
        return " ".join(re.findall(r"\w+", value.casefold()))

    seen = {question_key(value) for value in asked}
    questions = []
    for raw in FOLLOWUP.findall(text)[:8]:
        value = raw.strip()
        key = question_key(value)
        if (
            12 <= len(value) <= 160
            and value.endswith("?")
            and key not in seen
            and not (URL.search(value) or LINK.search(value) or REF.search(value))
        ):
            seen.add(key)
            questions.append(value)
            if len(questions) == 3:
                break
    return FOLLOWUP.sub("", text).strip(), questions


def _split_long(text: str):
    while len(text) > 3200:
        end = text.rfind(" ", 0, 3201)
        end = end if end > 0 else 3200
        yield text[:end]
        text = text[end:].lstrip()
    if text:
        yield text


def parse_answer(
    text: str,
    evidence: dict[str, Passage],
    required_scope: str | None,
    event: Callable[..., None],
    *,
    incomplete: bool = False,
    direct: bool = False,
    universe: str | None = None,
) -> tuple[list[Segment], list[CitationResponse]]:
    def degradation(reason: str) -> None:
        event("verify", "degraded", reason=reason)

    if REASONING.search(text):
        degradation("reasoning_markup_removed")
        text = re.sub(
            r"<(think|analysis|reasoning)\b[^>]*>.*?(?:</\1\s*>|\Z)",
            "",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
    if not text.strip():
        degradation("empty_text")
        return [], []
    # A marker on its own line belongs to the following paragraph.
    text = META_LINE.sub(r"\1\n", text.strip())
    blocks = BLOCK.split(text)
    expanded_reply = direct and (len(text) > 240 or len(blocks) > 1)
    if expanded_reply:
        degradation("direct_reply_basis_downgraded")
    if incomplete:
        last = blocks[-1].rstrip()
        if not SENTENCE.search(last) or not SENTENCE.search(last[-4:]):
            ends = list(SENTENCE.finditer(last))
            blocks[-1] = last[: ends[-1].end()] if ends else ""
            degradation("unfinished_tail_removed")

    def label_scope(label):
        raw = label[2] if label else None
        if not raw:
            return None
        normalized = raw.strip().casefold().replace(" ", "_")
        return (
            required_scope
            if required_scope and normalized == required_scope.casefold()
            else normalized
        )

    validated_scope = False
    if required_scope in MEDIUM:
        for block in blocks:
            label = LABEL.match(block.strip())
            if label_scope(label) == required_scope:
                validated_scope = True
                break
            prose = block.strip()[label.end() :] if label else block
            if not label_scope(label) and continuity(prose, None).media == (required_scope,):
                validated_scope = True
                break
    segments: list[Segment] = []
    citations: dict[str, CitationResponse] = {}
    for block in blocks:
        value = block.strip()
        label = LABEL.match(value)
        basis = label[1].lower() if label else "conversation" if direct else "general"
        if expanded_reply and basis == "conversation":
            basis = "general"
        scope = label_scope(label)
        if label:
            value = value[label.end() :].strip()
        value, link_count = LINK.subn(r"\1", value)
        value, url_count = URL.subn("", value)
        if link_count or url_count:
            degradation("model_link_removed")
        raw_refs = tuple(
            dict.fromkeys(
                next(part for part in match.groups() if part) for match in REF.finditer(value)
            )
        )
        value = REF.sub("", value).strip()
        if not value:
            degradation("empty_block_removed")
            continue
        if required_scope and (not direct or basis != "conversation") and scope != required_scope:
            detected = continuity(value, None)
            incompatible = detected.universes or any(
                media != required_scope for media in detected.media
            )
            if scope or not validated_scope or incompatible:
                event(
                    "verify",
                    "degraded",
                    reason="continuity_block_removed",
                    scope_error="conflicting" if scope or incompatible else "unmarked",
                )
                continue
            # The response has an explicit medium anchor. Keep this prose as unverified,
            # without promoting an omitted scope marker into sourced evidence.
            if basis == "sourced":
                basis = "general"
            degradation("missing_scope_marker_retained")
        refs = tuple(ref for ref in raw_refs if ref in evidence)
        if len(refs) != len(raw_refs):
            degradation("unknown_citation_removed")
        if basis == "sourced" and (
            not refs
            or universe
            or (scope and any(evidence[ref].continuity != scope for ref in refs))
        ):
            basis = "general"
            degradation("citation_basis_downgraded")
        elif not label and not direct and refs and not required_scope:
            # Bare references never establish the model's intended factual basis.
            degradation("missing_basis_metadata")
        if basis != "sourced":
            refs = ()
        if len(value) > 3200:
            # A split can detach a claim from the scope of its reference.
            if refs:
                basis, refs = "general", ()
            degradation("oversized_block_split")
        for ref in refs:
            passage = evidence[ref]
            provenance = passage.provenance
            citations[ref] = CitationResponse(
                id=ref,
                title=provenance.get("title"),
                source_url=passage.source_url,
                revision_id=passage.revision_id,
                continuity=passage.continuity,
                section=provenance.get("section"),
                license=provenance.get("license"),
                license_url=provenance.get("license_url"),
                attribution=provenance.get("attribution"),
                attribution_url=provenance.get("attribution_url"),
                chunk_id=passage.chunk_id,
                excerpt=passage.content[:1800],
            )
        if scope not in MEDIUM and scope != required_scope:
            scope = None
        segments.extend(
            Segment(text=part, basis=basis, refs=refs, continuity=scope)
            for part in _split_long(value)
        )
    return segments, list(citations.values())
