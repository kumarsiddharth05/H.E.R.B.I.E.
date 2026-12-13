# V3.3 conversational recovery

The production prompt in [model_first.py](../src/herbie/model_first.py)
asks for natural Markdown, direct factual answers, thoughtful analysis and
contextual follow-ups. It removed grounding classification labels, a separate
no-evidence instruction set and narration of coverage gaps. Retrieval
continues to supply the unchanged question, relevant transcript and admitted
passages, with structured registry facts in a separate background field. The
passage field is omitted when empty.

Plain Markdown can cite validated request-local passage IDs. The parser
accepts grouped references, removes known internal markers, preserves exact
excerpts, and discards malformed follow-up metadata. Source identity,
provenance and explicit continuity checks remain deterministic. Semantic
support still depends on model behavior and review. A verified ID alone
does not establish entailment.

Browser requests with a progress ID use real upstream SSE for Groq and
Gemini text models. The existing progress endpoint returns sanitized text
snapshots while the original chat request is open. The completed response
returns validated citations and provider usage when supplied. Gemma,
Cloudflare, NVIDIA and OpenRouter keep their buffered adapters. Every route
still uses one selected provider without automatic retries or fallback.

The preview omits reasoning fields, unfinished reference syntax and optional
metadata. Cancellation closes an established upstream response and prevents
persistence. If response headers have yet to arrive, closure happens when
the response opens or the connection times out. An interrupted preview
already received by the browser is labeled incomplete and remains unsaved.
A provider-confirmed output-limit finish uses the existing partial-answer
path. Provider-side cancellation and token use were not verified.

Verification uses mocked providers and browser fixtures. No live generative
calls were made. Natural response quality and live provider streaming
latency remain for owner evaluation.

[Groq streaming](https://console.groq.com/docs/text-chat) ·
[Gemini GenerateContent API](https://ai.google.dev/api/generate-content)

## Galactus and Celestials follow-up

The saved manual trace resolved Galactus from prior context and had no
Celestials registry match. It selected five passages under Galactus-only
retrieval. The registry now includes Celestials and revision-pinned facts
on Galan's origin and the distinction between the two subjects. A replay of
the same follow-up with Galactus context admitted Galactus and Celestials
passages in one search.

Twelve section passages were staged and appended in the active namespace.
The authoritative SQLite sync target matched all 918 remote records.
The Celestials pack and its insertion manifest can be supplied to
`evaluation.persist_marvel` with `--staged` and `--manifest`.
The shared metadata parser strips repeated follow-up markers from streamed
previews and final prose while preserving valid suggestions and later prose.
No live generative requests were made for this correction.
