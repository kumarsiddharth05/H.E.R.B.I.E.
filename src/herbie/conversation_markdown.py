"""Turn untrusted model Markdown into provenance-bearing transcript segments."""

import re
from collections.abc import Callable, Iterable

from herbie.assistant_response import CitationResponse, Segment
from herbie.query_resolution import MEDIUM, continuity
from herbie.retrieval import Passage

LABEL = re.compile(
    r"^\[(general|sourced|quote|speculation|conversation)"
    r"(?:\|([\w -]{1,32}))?\][ \t]*(?:\n[ \t]*)?",
    re.IGNORECASE,
)
REFERENCE = r"(e-[\w-]+|e\d+(?:-s\d+)?|\d+|source[ _:-]+\d+)"
REF = re.compile(
    rf"\[\s*{REFERENCE}\s*\]|【\s*{REFERENCE}\s*】|［\s*{REFERENCE}\s*］", re.IGNORECASE
)
PAREN_REFS = re.compile(r"\(\s*(e\d+(?:-s\d+)?(?:\s*,\s*e\d+(?:-s\d+)?){0,7})\s*\)", re.I)
LINK = re.compile(r"!?\[([^\]\n]*)\]\(\s*[^)\n]*\)")
URL = re.compile(r"(?i)(?:https?://|www\.)[^\s<>\])]+")
REASONING = re.compile(r"<(?:think|analysis|reasoning)\b[^>]*>", re.IGNORECASE)
META_LINE = re.compile(
    r"(?im)^(\[(?:general|sourced|quote|speculation|conversation)(?:\|[\w-]+)?\])[ \t]*\n[ \t]*\n+"
)
BLOCK = re.compile(r"\n[ \t]*\n")
MARKER_BOUNDARY = re.compile(
    r"(?im)(?<!\n)\n(?=[ \t]*\[(?:general|sourced|quote|speculation|conversation)"
    r"(?:\|[\w -]{1,32})?\](?:[ \t]|$))"
)
SENTENCE = re.compile(r"""[.!?]["'”’)*_]*(?=\s|$)""")


FOLLOWUP_DELIMITER = re.compile(r"\[\[followup\b[ \t]*\]*", re.I)
FRAMEWORK_ARTIFACT = re.compile(
    r"【registry_background】[ \t]*(?:\r?\n[ \t]*)?\[\[[^\]\r\n]{1,240}\]\]",
    re.I,
)


def followup_parts(text: str) -> tuple[str, list[str]]:
    """Separate optional metadata even when a provider repeats markers inline."""
    prose = []
    suggestions = []
    after_metadata = False
    for line in text.split("\n"):
        if not FOLLOWUP_DELIMITER.search(line):
            if after_metadata and re.fullmatch(r"[\] \t]*", line):
                continue
            prose.append(line)
            after_metadata = False
            continue
        after_metadata = True
        answer, *items = FOLLOWUP_DELIMITER.split(line)
        prose.append(answer.rstrip())
        suggestions.extend(item.strip().rstrip("] \t") for item in items)
    answer = re.sub(r"(?i)\[\[follow(?:u)?[ \t]*\Z", "", "\n".join(prose))
    return answer, suggestions


def split_followups(text: str, asked: Iterable[str]) -> tuple[str, list[str]]:
    def question_key(value: str) -> str:
        return " ".join(re.findall(r"\w+", value.casefold()))

    seen = {question_key(value) for value in asked}
    questions = []
    prose, proposed = followup_parts(text)
    for raw in proposed[:8]:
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
    answer = re.sub(r"(?im)^[ \t]*\[\[clarify\b[^\n]*$", "", prose).rstrip()
    closing = re.split(r"(?<=[.!?])\s+", answer)[-1] if answer.endswith("?") else ""
    if closing:
        words = set(question_key(closing).split())
        questions = [
            value
            for value in questions
            if len(words & set(question_key(value).split()))
            / max(1, len(words | set(question_key(value).split())))
            < 0.75
        ]
    # A provider may leave a heading above the extracted follow-up lines.
    lines = answer.splitlines()
    if lines and re.fullmatch(r"[ \t]{0,3}#{1,6}[ \t]+.+", lines[-1]):
        lines.pop()
    return "\n".join(lines).strip(), questions


def _split_long(text: str):
    while len(text) > 3200:
        end = text.rfind(" ", 0, 3201)
        end = end if end > 0 else 3200
        yield text[:end]
        text = text[end:].lstrip()
    if text:
        yield text


def quote_options(evidence: dict[str, Passage]) -> dict[str, tuple[str, str]]:
    options = {}
    for ref, passage in evidence.items():
        prose = " ".join(passage.content.split())
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", prose)
        for index, sentence in enumerate(sentences[:12], 1):
            if 24 <= len(sentence) <= 550 and not URL.search(sentence):
                options[f"{ref}-s{index}"] = (ref, sentence)
    return options


def parse_answer(
    text: str,
    evidence: dict[str, Passage],
    required_scope: str | None,
    event: Callable[..., None],
    *,
    incomplete: bool = False,
    direct: bool = False,
    universe: str | None = None,
    quotes: dict[str, tuple[str, str]] | None = None,
    plain_prose: bool = False,
) -> tuple[list[Segment], list[CitationResponse]]:
    def degradation(reason: str) -> None:
        event("verify", "degraded", reason=reason)

    text, artifact_count = FRAMEWORK_ARTIFACT.subn("", text)
    if artifact_count:
        degradation("internal_framework_artifact_removed")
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
    # Normalize reference-only parentheses. Citation lookup still requires an
    # explicit basis, a request-local ID and compatible continuity.
    text = PAREN_REFS.sub(
        lambda match: " ".join(f"[{ref.strip()}]" for ref in match[1].split(",")), text
    )
    text = re.sub(
        r"(?:\[|【|［)\s*(e\d+(?:-s\d+)?(?:\s*[,;]\s*e\d+(?:-s\d+)?)+)\s*(?:\]|】|］)",
        lambda match: " ".join(f"[{ref.strip().lower()}]" for ref in re.split("[,;]", match[1])),
        text,
        flags=re.I,
    )
    # A marker on its own line belongs to the following paragraph.
    text = META_LINE.sub(r"\1\n", text.strip())
    blocks = BLOCK.split(MARKER_BOUNDARY.sub("\n\n", text))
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

    def reference_ids(value: str) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                next(part for part in match.groups() if part).lower()
                for match in REF.finditer(value)
            )
        )

    # A stand-alone reference can only continue the immediately preceding explicitly
    # sourced paragraph. A detached reference never upgrades general prose.
    attached = []
    for block in blocks:
        if attached and reference_ids(block) and not REF.sub("", block).strip():
            prior = LABEL.match(attached[-1].strip())
            if prior and prior[1].lower() in {"sourced", "quote"} and not direct:
                attached[-1] += " " + block.strip()
                event("verify", "normalized", reason="reference_continuation")
                continue
        attached.append(block)

    segments: list[Segment] = []
    citations: dict[str, CitationResponse] = {}
    for block in attached:
        value = block.strip()
        label = LABEL.match(value)
        basis = label[1].lower() if label else "conversation" if direct else "general"
        if expanded_reply and basis == "conversation":
            basis = "general"
        scope = label_scope(label)
        if label:
            value = value[label.end() :].strip()
        if plain_prose:
            value = re.sub(
                r"\[(?:general|sourced|conversation|speculation|quote)(?:\|[\w -]+)?\]",
                "",
                value,
                flags=re.I,
            ).strip()
        value, link_count = LINK.subn(r"\1", value)
        value, url_count = URL.subn("", value)
        if link_count or url_count:
            degradation("model_link_removed")
        raw_refs = reference_ids(value)
        value = REF.sub("", value).strip()
        if raw_refs:
            value = re.sub(r"[ \t]+([,.!?;:])", r"\1", value)
            value = re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", value)
        if not value and basis != "quote":
            degradation("orphan_reference_removed" if raw_refs else "empty_block_removed")
            continue
        if plain_prose and not label and not direct and raw_refs:
            basis = "sourced"
        if plain_prose and not label and required_scope:
            detected = continuity(value, None)
            if (
                detected.media
                and required_scope in MEDIUM
                and required_scope not in detected.media
                or detected.universes
                and universe
                and universe not in detected.universes
            ):
                degradation("continuity_block_removed")
                continue
            scope = required_scope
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
            if basis == "quote":
                degradation("quote_scope_missing")
                continue
            if basis == "sourced":
                basis = "general"
            degradation("missing_scope_marker_retained")
        quote = None
        if basis == "quote":
            selected = (quotes or {}).get(raw_refs[0]) if len(raw_refs) == 1 else None
            if selected and not value:
                ref, quote = selected
                raw_refs = (ref,)
            else:
                quote = " ".join(value.split())
            refs = tuple(ref for ref in raw_refs if ref in evidence)
            passage_text = " ".join(evidence[refs[0]].content.split()) if len(refs) == 1 else ""
            if (
                direct
                or len(raw_refs) != 1
                or not 24 <= len(quote) <= 650
                or quote not in passage_text
                or universe
                or (scope and evidence[refs[0]].continuity != scope)
            ):
                degradation("source_quote_rejected")
                continue
            value = "> " + quote
            basis = "sourced"
        else:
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
                excerpt=quote or passage.content[:1800],
                source_type=provenance.get("source_type"),
            )
        if scope not in MEDIUM and scope != required_scope:
            scope = None
        segments.extend(
            Segment(text=part, basis=basis, refs=refs, continuity=scope)
            for part in _split_long(value)
        )
    return segments, list(citations.values())
