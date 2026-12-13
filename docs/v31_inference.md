# V3.1 single-call inference

Baseline checkpoint `fad0142`. V3 previously called Decide on each turn and
Compose on substantive turns. Invalid Decide stopped immediately, and
greetings often completed with Decide alone. Native schema or a prompt schema
was part of the routing request. Preparation and generation were sequential.
The existing corrective-pass report preserves real provider observations.

| Metric | V3 | V3.1 |
| --- | --- | --- |
| Generative attempts for a substantive turn | 2 | 1 |
| Greeting | 1 | 1, no vector search for standalone greetings |
| Startup, local status, model choice and conversation management | 0 | 0 |
| Unselected routes | 0 | 0 |
| System prompt UTF-8 bytes on a substantive turn | 702 + 1,169, plus routing schema | 1,319, no routing schema |
| History entry budget | 2,300 + 3,800 bytes across stages | Up to 3,800 bytes once |
| Standard evidence text budget | Up to 3,600 bytes | Up to 3,600 bytes |
| Provider usage and end-to-end latency | See saved V3 traces | New live measurements pending |

The request counts were checked offline with mocked providers and HTTP
transport. Byte counts describe prompt construction. Provider token usage
and latency cannot be compared with mocked timings. Historical NVIDIA
follow-up used 682 input tokens for Decide and 1,430 for Compose, finishing
in 20.351 s. Historical Gemini failed before receiving headers in a later
Decide replay. V3.1 removes that separate waiting stage, while generation
can still hit upstream limits. No V3.1 live requests were made.

Python preserves the original question and compiles recent turns, a few
lexically relevant earlier user messages, entity and alias candidates, scope,
and exact passages from up to two deduplicated hybrid queries. Follow-up
retrieval can use a prior user topic or topic hint. Explicit scope remains
authoritative, and comparing versions does not automatically inherit the
last scope. The complete transcript stays in SQLite. An extended-history
fixture checks retained earlier context and bounded serialization.
Hybrid searches use Upstash hosted retrieval and are counted separately.
There is no retrieval cache or LLM summarizer.

One selected provider produces Markdown with optional scope, citation and
clarification markers. Python validates evidence IDs against supplied passages,
reconstructs provenance, extracts follow-ups, and persists output. Exact
quotes retain sentence validation. Optional metadata has no repair call. The
older qualified route set, free-access checks and top-right selector remain
in use for all 17 routes. Previous qualifications are historical evidence;
normal usage can record compatibility for additional routes.

Startup, readiness, model selection and conversation loading or management
do not invoke a generative adapter. Titles are derived locally and suggestions
come from the answer. Image discovery and rendering use no generative model.
Submission and explicit regeneration are the only V3 generation entry points.
Concurrent submissions to one saved conversation are refused while its turn
is active, regardless of provider. The client also blocks overlapping sends.
A 429, timeout, truncation or invalid response cannot trigger a second model
call. Manual retries and cooperative cancellation remain available.

The local rotating turn diagnostic log in `data/` records conversation ID,
trace ID, provider and requested model, timestamps, generation attempt,
estimated input (UTF-8 bytes divided by four, rounded up), actual usage,
reported output and reasoning, cached input when available, cost when
reported, finish status, transport timings and quota headers. It omits
credentials and prompt contents. Treat timeouts after submission as
potentially consumed and reasoning usage as part of provider totals where
applicable. Progress polling has no inference cost. The existing buffered
response path still validates citations before publication.

Run `npm run dev:v3` from the repository root. Open the top-right model
selector, send a substantive question, then a contextual follow-up. Observe
one `compose` attempt per turn and a separate `retrieval` record in
`data/conversations.v2-diagnostics.jsonl` (or the log beside the configured
conversation database). Run `npm test` for regression checks. Natural
conversation quality, provider latency and billed-free usage on the new
path need user-controlled live verification.
