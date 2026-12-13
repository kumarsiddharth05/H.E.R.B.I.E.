# Module status

## V3 Marvel intelligence

The reference-driven Chrome workspace, optional editorial response fields,
latest-answer regeneration and the separate 425-passage corpus are in
review. Live verification covers conversational persistence, provider switching,
generated editorial copy, and the expanded retrieval namespace. Production
qualification remains open on grounded answer quality and extended conversation.
[V3 implementation and verification](v3_marvel_intelligence.md)

## V2 model-first preview

The opt-in V2 workspace, API and conversation path are implemented. V1 remains
the default at the engine boundary. V2 uses compact structured routing and
natural-language Markdown answers with provenance-aware verification.
Bounded Cloudflare checks exercised live turns, including persistence of a
truncated answer. Factual quality and hosted retrieval for the staged Venom
and symbiote packs remain open. See [preview verification](model_first_preview.md).

The V2 composer supports manual provider and model switching in a saved
conversation. Groq and Cloudflare are ready. SambaNova remains retryable
after its last rate limit. Inferbase and OVHcloud are constrained by
routing policy and quota respectively. Gemini, OpenRouter and NVIDIA
require local credentials to exercise their candidate routes.
[Current provider verification](v2_provider_availability.md)

## Module 1 — completed

Implemented the repository foundation, source feasibility review, and
English Wikipedia acquisition prototype. The GitHub Actions workflow is
configured for pushes and pull requests. Hosted execution requires a
GitHub repository.

The repository display name is H.E.R.B.I.E. The installed distribution and
import package are `herbie`. Local verification after renaming passed all
19 existing tests, Ruff lint, Ruff formatting, and `herbie-acquire --help`
using CPython 3.12.16. The saved snapshot was preserved byte for byte.

### Deterministic verification

- Built and installed `herbie==0.1.0` with its
  declared development extra in a fresh CPython 3.12.16 environment.
- Pytest 9.2.0 reported 19 passed in 3.11 seconds. HTTP responses are mocked
  and the article fixture is synthetic.
- Ruff 0.17.7 lint and format checks passed. The installed
  `herbie-acquire --help` entry point exited 0.
- Git ignore checks confirmed that local environment configuration, the
  smoke snapshot, and the verification environment are excluded.

### Live source verification

On December 12, 2026 at 00:48 IST, the CLI attempted all 12 configured
Wikipedia titles, saved 12 records, reported zero duplicates and zero
failures, and exited 0. The run used approved network access after the
default sandbox could not resolve the host. A separate siteinfo probe
confirmed CC BY-SA 4.0. The ignored local snapshot is
`data/wikipedia-smoke.json`. Post-run inspection verified 12 unique IDs,
revision and attribution links on every record, and all 12 SHA-256 hashes
against the stored text. Total extracted text was 28,437 Unicode code points.

| Article | Revision |
| --- | ---: |
| Doctor Doom | 1390957490 |
| Spider-Man | 1390572926 |
| Iron Man | 1389507755 |
| Thor (Marvel Comics) | 1389051853 |
| Thanos | 1386105335 |
| Scarlet Witch | 1390701519 |
| Fantastic Four | 1390887181 |
| Secret Wars | 1390933768 |
| Secret Wars (2015 comic book) | 1390124942 |
| The Infinity Gauntlet | 1390604230 |
| Marvel Cinematic Universe | 1390834215 |
| Avengers: Infinity War | 1389725583 |

Reproduce with the acquisition command in the [README](../README.md).
Wikipedia revisions may change. The separate Wikidata probe and Marvel
developer endpoint observations are documented in
[source feasibility](source_feasibility.md).

### Module 1 limitations

The sample consists of article leads, with no section hierarchy or individual
inline references. The site-wide text license applies to eligible contributed
text. Scaling requires review of page-level exceptions and a process for
retaining release and attribution obligations. Exact historical reproduction
requires revision-pinned text. Character variants and canon reconciliation
remain future work.

## Module 2 — completed

Module 2 introduces versioned source, canonical entity and chunk records,
evidence-based scope metadata, approved Wikidata lookups, and transactional
SQLite ingestion. The `herbie-ingest` CLI supports incremental merge and
explicit source removal with `--prune`. See [architecture](architecture.md)
for matching, chunking and persistence rules.

### Local verification

Rebuilt and installed the package on CPython 3.12.16. Pytest ran all 19
acquisition cases and 22 normalization and ingestion cases successfully.
Ruff lint and formatting checks passed, both installed CLI help commands
exited 0, and the installed ingestion CLI replayed the saved corpus
successfully. Final audit added three cases and ran the complete
44-test suite on CPython 3.12.16. All passed, along with Ruff lint and
formatting. Mocked tests run separately from the live request below.

The audit verified that word-run estimates can undercount subword tokens
and that a title change detaches a sitelink match until the new title is
verified. A revision replaces affected chunk IDs, even when text hashes
are unchanged. Explicit pruning removed the deleted source and its
derived records while leaving an unrelated source's chunk intact.

### Live integration verification

The original 12-document Wikipedia snapshot was used unchanged. A separate
live Wikidata request matched all four requested exact English Wikipedia
sitelinks:

| English Wikipedia title | Wikidata ID | Wikidata revision |
| --- | --- | ---: |
| Doctor Doom | Q430178 | 2578298040 |
| Scarlet Witch | Q929285 | 2579968798 |
| Spider-Man | Q79037 | 2580242378 |
| Thor (Marvel Comics) | Q717588 | 2576594180 |

The run inserted 12 source records and 12 subject entities and generated
36 chunks. Counts by passage scope were 11 Marvel Comics, 8 MCU,
1 other adaptation, 5 mixed and 11 unresolved. Estimated passage size
ranged from 82 to 219 tokens, including short leads and tail chunks.
All 36 passages preserved lead-only provenance with null section names
and passed content-hash recomputation. A separate offline replay reported
12 unchanged sources and zero writes to logical records. All three
tables compared equal before and after the replay, and SQLite integrity
and foreign-key checks passed. The ignored database is
`data/module2-smoke.sqlite`.

### Remaining limits

The smoke corpus contains only English Wikipedia introductions. It does
not establish coverage of comic issues, episodes, variants or article
sections. Exact sitelinks were checked for four subjects. The remaining
eight use source-bound IDs. The passage classifier uses a small explicit
vocabulary, so unresolved results are expected and cross-media mentions
can produce mixed labels. Hosted CI has not run.

## Module 3 — completed

Upstash Vector is the primary adapter. Qdrant Managed Cloud remains optional
and covered by mocked tests. Its live verification is blocked by mandatory
payment verification. The provider-independent planner keeps SQLite
authoritative and maintains the derived corpus namespace through incremental
writes, stale-record deletion, and bounded visibility checks.

### Resume and live verification

The earlier attempt stopped while reading account information because the
Python SDK does not expose the top-level index type. It had not reached
upserts. Before resuming, the authenticated index reported zero leftover
probe namespaces. The corrected two-record preflight verified 1,536 dense
dimensions, COSINE, hosted text-embedding-3-small and BM25. A hybrid query
returned both synthetic records. A metadata filter returned only its matching
record. Individual deletion was confirmed, then both test records and their
namespace were cleaned up.

The original 36-chunk corpus passed the Upstash preflight with 384–1,096
UTF-8 bytes per chunk against the conservative 8,191-byte guard. The
credentialed initial sync wrote 36 points using 36 hosted embedding inputs.
The immediate replay reported 36 unchanged points and zero embeddings,
modifications or removals. All remote IDs, text, content hashes and
provenance matched SQLite. A vector fetch verified both vector types on a
corpus sample. In a fresh isolated synthetic corpus, a metadata-only update
changed one record, reused one vector pair and requested zero new
embeddings. Pruning deleted that record and the temporary namespace was
cleaned up. The main corpus remained intact.

### Local verification

All 69 regression tests passed on Python 3.12.16. Ruff lint and formatting
checks passed. The rebuilt package passed installed CLI offline preflight.
The Qdrant MiniLM tokenizer is exercised only by the Qdrant adapter. CI
is configured for both adapters. Hosted CI has not run.

## Module 4 — completed

Module 4 adds read-only `herbie-search`, registry-based identity resolution,
continuity evidence and filters, hosted dense/sparse/hybrid retrieval,
passage deduplication, and result schema v1. The live Upstash benchmark
matched all labeled evidence within five ranks for eleven supported
questions across four configurations. Both unsupported or out-of-domain
questions still returned neighbors in every mode.
[Methodology and results](retrieval_benchmark.md)

The complete offline regression suite passed 82 tests with two opt-in
live cases skipped. Both live cases passed separately, and the SQLite
checksum remained unchanged. Ruff lint and formatting checks passed.
The checkpoint regression rerun reproduced 82 passes and two opt-in
skips. The published benchmark and its lead-only coverage limits are
preserved.

Module 3's indexing behavior and corpus identifiers remain compatible
with the accepted checkpoint. No retrieval operation writes to the
index or corpus.

## Module 5 — completed

Added the standalone `herbie-llm` CLI and provider-independent text
generation with Groq, Google Gemini, OpenRouter and hosted NVIDIA NIM
REST adapters. The versioned envelope
includes model identity, attempt history, schema validation, normalized
errors, local latency and cumulative reported usage. Retry and fallback
remain bounded and visible. The CLI requires an explicit model and
free-access confirmation for each configured target.

On December 12, 2026, the complete local regression suite passed 114
tests with two opt-in live retrieval tests skipped. Ruff lint, Ruff
format checking and `git diff --check` passed. Earlier installed-package
checks verified CLI help and that an unconfigured request fails closed.

OpenRouter smoke and bounded evaluation runs completed on two verified
NVIDIA free routes. The authenticated quota counter reconciled all 17
requests with zero billed daily usage. Both models passed all seven
common cases, including reasoning and prompt JSON. Super VL also passed
native JSON Schema validation. Ultra's native case was not sent.

Gemini's API key and model were verified separately. The operator
confirmed free-tier quota in AI Studio. The initial smoke request
timed out. The evaluation with a longer timeout then completed eight
cases and passed seven. Its prompt JSON passed schema validation and
failed the exact-value check. A single diagnostic with the same case
returned the expected values. The original benchmark score is preserved.

Groq completed its smoke and all eight cases on the Free plan. Both
hosted NVIDIA models passed smoke and completed their assigned suites.
Direct Super VL passed all seven common cases and reached the output
limit on native JSON. Lightning passed five of seven common cases.
The session used the authorized 9 Groq, 17 NVIDIA and 1 Gemini calls.
NVIDIA's account-specific quota remains unpublished in this account's
catalog and response headers. Gemini and OpenRouter baseline artifacts
retain their checksums.

The accepted default is Groq GPT-OSS 120B, with OpenRouter Super VL free
and then Gemini Flash for eligible technical failures. Exact free-route
confirmation is still required. The checkpoint verification passed 115
offline tests, with two opt-in live retrieval tests skipped. Ruff lint,
formatting and `git diff --check` passed. Hosted CI has not run.
[Provider evaluation](llm_providers.md)

Module 4 retrieval and its benchmark were preserved. Module 5 is frozen
at `042c394`.

## Module 6 — accepted for continued development

Added `herbie-ask` with bounded evidence assembly, request-scoped
references, native structured generation, a single optional repair,
trusted citation reconstruction, and explicit abstention and failure
states. Frozen retrieval and provider interfaces remain in use. No
conversation state or agentic retrieval was added.

The live 37-case pilot achieved 26/29 factual correctness, 34/34 citation
validity, 28/29 semantic support, 13/13 continuity accuracy, and 7/7
appropriate abstentions. One of 29 factual claims was unsupported.
Factual correctness fell short of the 90% target. Two requests hit the
output limit and failed closed. A separate higher-budget hypothetical
diagnostic passed. The baseline and independent case review are preserved.
[Grounded evaluation](rag_evaluation.md)

The local suite passed 137 tests with two opt-in live retrieval tests
skipped. Ruff lint, Ruff formatting and `git diff --check` passed. An
offline package rebuild verified the installed CLI and its structured
retrieval failure with zero remote calls. Hosted CI has not run.

### Targeted hardening · awaiting review

Factual claims now require verbatim support in the cited passage. Partial
answers carry explicit unanswered components. The app abstains on
standalone canon-revision requests when retained evidence lacks a revision
signal. The default completion cap is 2,048 tokens. Truncated responses
fail closed, and validation repair remains bounded.

The full 37-question rerun achieved 27/29 factual correctness, 33/33
citation validity, 32/32 supported factual claims, 13/13 continuity, and
7/7 expected abstentions. Both original output-limit cases finished
within the revised cap. The full run still failed closed on validation
for the fabricated-citation case. The final targeted replay after removing
the fabricated citation directive returned a supported answer. The
original and revised full-run scores are preserved separately.

Four of five holdout cases ran before the token reservation would no
longer fit the known free daily allowance. The fifth awaits a verified
quota window. Offline verification passed 149 tests with two opt-in live
retrieval skips. Ruff lint, formatting and `git diff --check` passed.
Module 6 remains open for review. [Evaluation report](rag_evaluation.md)

### Groq freeze review

The freeze review preserved both full pilot artifacts and all labels.
Current validators accepted the 36 non-failure results in the revised
artifact and the saved targeted citation correction. The remaining
revised result failed closed. The holdout's factual miss was traced to
its compact evidence budget and ensuing validation rejection. The
evaluation report reconciles factual correctness, abstentions, citations,
and inferences. A local credential scan found zero exact matches in
Git-visible files, the index, or the saved RAG reports.

The operator confirmed the Free-plan dashboard showed approximately
200,000 daily tokens consumed and that no reset was verified at the
time of the review. The hypothetical holdout and complete post-fix
benchmark now belong to Module 11. [Freeze verification](rag_evaluation.md#freeze-verification--december-12-2026)

### OpenRouter Super VL · reviewed through 32 of 37 cases

An explicit evaluation run used the free Super VL route with the frozen
native Schema adapter and no fallback. Both attempts at the outstanding
hypothetical holdout exhausted their completion budgets and failed closed.
The partial pilot achieved 25/27 factual correctness, 29/29 citation
validity and semantic support, 10/13 continuity, and 1/4 expected
abstentions. OpenRouter's daily counter reached its free limit with zero
reported spend. The last five Super VL cases remain unevaluated. Groq
remains the configured default and its benchmark artifacts are preserved
separately.
[OpenRouter evaluation](rag_openrouter_evaluation.md)

### Provisional checkpoint and open verification

Module 6 was provisionally checkpointed at `d8e22b1`. Its offline and
recorded live evidence is sufficient for continued development.

Groq GPT-OSS 120B remains the primary RAG model. Super VL is unsuitable
for automatic production RAG fallback pending qualification. Its free
route missed continuity and abstention targets and exhausted the
reasoning budget on both hypothetical holdout attempts. Gemini's RAG
suitability remains unverified. The RAG CLI leaves Super VL and Gemini
out of automatic fallback. Explicit evaluation and the Module 5 provider
adapters remain available.

The checkpoint preserves the original and revised Groq pilot reviews,
the partial Super VL review, holdout labels and scores. Raw benchmark
artifacts remain in ignored `data/` and are checksum-bound to the
corresponding reviews. The outstanding end-to-end checks have moved to
[Module 11 acceptance](#module-11--final-integration-acceptance). Super
VL's incomplete 32-case record is retained as-is.

## Module 7 — accepted for continued development

Module 7 is checkpointed at `7c2ea8e`.

`herbie-chat` creates, reads, continues and deletes conversations in a
separate SQLite store. Conversation and message UUIDs identify the
transcript and each turn. A revision check prevents a stale response
from being inserted after a concurrent write. User and assistant message
persistence is atomic, and deletion cascades within the selected session.

The resolver uses bounded user-question history for pronouns, aliases,
short topic substitutions and continuity changes. Ambiguous references
return a clarification. Assistant transcript text is excluded from
prompt assembly and cannot become evidence. Answered turns reuse the
Module 6 retrieval and claim validation contract with fresh passages.

Offline verification passed 169 tests, with two opt-in live retrieval
tests skipped. Ruff lint, formatting and `git diff --check` passed. The
installed `herbie-chat` executable created a temporary conversation,
recorded a local clarification, showed the transcript and deleted it.
Conversational generation was tested with mocked inference. The live
conversation checks have moved to
[Module 11 acceptance](#module-11--final-integration-acceptance).

## Module 8 — bounded orchestration, offline verified

Module 8 is checkpointed at `c761c3b`.

`herbie-agent` orchestrates typed entity, continuity, knowledge retrieval
and source inspection tools. It decomposes compound questions and uses
accumulated evidence to choose up to two additional search rounds. It
tracks and suppresses duplicate lookups, ranks and deduplicates passages,
and clarifies unresolved identity or continuity before remote work.
Generation, fallback and repair share a request bound. The original
question and citation contract are preserved. Conversation mode continues
an existing SQLite session with fresh retrieval and user-authored context.

GPT-OSS 120B remains primary. The agent's automatic fallback accepts
only qualified Groq targets. Module 8 adds no cloud dependency or
provider configuration change. The regression suite passed 188 tests
with two opt-in live retrieval skips. Ruff lint, formatting and
`git diff --check` passed. An installed CLI smoke test verified stateless
and conversational clarification with zero remote calls. The live
agentic integration evaluation belongs to Module 11.

## Module 9 — FastAPI backend, offline verified

Module 9 is checkpointed at `4d3d73c`.

The API exposes health, dependency readiness, grounded chat, and
conversation creation, listing, transcript reads and deletion. Chat
supports stateless and persistent requests. The public contract keeps
validated citations and attribution, continuity, clarification and
abstention. Overlapping turns use the existing SQLite revision check.
Stale or failed turns cannot add a partial transcript.

The offline regression suite passed 207 tests, with two opt-in live
retrieval tests skipped. Ruff lint, formatting and `git diff --check`
passed. The local Uvicorn smoke test verified liveness, intentional
unready status with provider credentials disabled, OpenAPI, and a
conversation lifecycle including a persisted clarification. Mocked
API tests verified grounded citations, concurrent commits, timeouts,
quota exhaustion and provider unavailability.

Live API inference and readiness against configured cloud dependencies
remain in [Module 11 acceptance](#module-11--final-integration-acceptance).

## Module 10 — web workspace, offline verified

The React workspace uses the four supplied design references, a dark-led
mint palette, locally bundled Gantari, and system, light and dark modes.
Conversation history, the composer, grounded reply states and source
inspection adapt to desktop and mobile. The backend added atomic saved
assistant metadata, deterministic first-question titles and manual
renaming. Existing transcripts retain their original messages and
statuses. Citation details become available for new structured replies.

The backend regression suite passed 209 tests with two opt-in live
retrieval skips. Ruff lint, formatting and the Git whitespace check
passed. The TypeScript and Vite production build succeeded. Seven
Playwright tests passed in Chrome with mocked API responses. Desktop
and mobile captures in both themes were visually reviewed against the
design references. A separate Chrome-to-FastAPI loopback smoke test
verified persisted clarification, titles, renaming, reload, deletion,
and local font loading with cloud credentials disabled.

Live cloud integration and final system acceptance remain in Module 11.

## Module 11 — final integration acceptance

Provisionally complete for local handoff. Final live qualification
remains pending.

[Live verification report](module11_live_verification.md)
[Local startup, security review and replay recovery](module11_operations.md)

The live checks below qualify the integrated assistant after the
independently testable modules. Use the approved free cloud routes,
verify quota before generation, and preserve model-specific artifacts.
Earlier benchmark results remain the baseline. Repeat a validated
component benchmark only when a material change makes it relevant.

- **GPT-OSS 120B provider qualification.** Compare availability and
  evidence replay on the exact model across direct and gateway routes.
  Cloudflare completed the eight-case replay within free quota and
  passed seven case criteria. Its hypothetical draft failed grounded
  consistency validation. Cloudflare remains available for explicit
  testing and unqualified for automatic fallback. A targeted replay
  reproduced the validation failure, and the corrected hypothetical
  prompt passed a separate replay. Groq stays primary.
  [Qualification report](gpt_oss_120b_qualification.md)

- **Grounded RAG.** The Groq post-fix run stopped after 21 of 37 cases
  on a token-rate HTTP 429. Both bounded attempts at its outstanding
  hypothetical holdout failed closed. Live acceptance remains open.
  Frozen labels, scoring and earlier provider results remain on file.
- **Conversation, agent and API.** Seven live loopback scenarios
  passed against Upstash and Groq, including pronouns, ambiguous requests,
  continuity switches, session isolation, bounded decomposition and
  abstention. The API verified readiness, saved citation restoration and
  deletion. Timeouts and unavailable-provider responses remain covered
  by the deterministic regression suite.

## Framework-first response architecture — implementation review

Baseline: `414c67f`. The V2 service now prepares typed per-turn framework
state from the existing compiled retrieval context and independent entity
registry before its single narrative inference. The registry facts and
relationships are passed to the framework and removed from the model input.
The final response can persist typed blocks, resolved subjects, sourced
relationships and facts, asset associations, and stage outcomes. Older
responses retain the V2/Markdown compatibility path. Visual work runs
concurrently with narrative generation under the turn deadline; incomplete
work is reported as unavailable rather than complete. Raw model stream
previews are hidden while provider streaming remains cancellable.

Focused response-framework tests passed (53 tests); the complete backend
suite passed (303 passed, 2 skipped). Ruff check and format checks pass for
the changed Python files, and the frontend production build passes. Browser
review on port 5173 visibly rendered resolved subjects, sourced
relationships, structured facts and source controls from the saved chat
response. The targeted Playwright replay reported one passing test and saved
desktop screenshots under `frontend/test-results/framework/`. No live
generative or image-search requests were made.
