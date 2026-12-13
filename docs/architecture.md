# H.E.R.B.I.E. architecture

## V2 conversation preview

`HERBIE_ENGINE` selects the chat engine at startup. V1 is the default.
V2 uses a compact decision contract with native schema or locally validated
prompt JSON, bounded read-only retrieval and
natural-language Markdown composition. It verifies each answer segment
against request-local evidence IDs and selected continuity. It shares the API, provider adapters,
SQLite transactions and current Upstash index with V1. Source metadata
always comes from retrieval. Saved V2 segments identify a paragraph as
sourced, general, speculative or conversational. The free-model allowlist
and provider selection remain server-owned. Each request pins one provider and
model. The capabilities endpoint separates access, inference compatibility and
agent answer quality. [V2 design](model_first_preview.md) ·
[Provider availability](v2_provider_availability.md)

## Module 1 decisions

- The CLI reads an explicit title list and fetches plain-text introductions
  through English Wikipedia's Action API. This provides a bounded feasibility
  sample. Requests run serially with a descriptive User-Agent, socket timeout,
  `maxlag` and bounded backoff. The CLI stops the batch on access denial,
  DNS resolution failure or exhausted throttling. A server delay beyond
  30 seconds ends the batch.
- Input redirects resolve to stable wiki-qualified page IDs. The adapter
  excludes disambiguation pages and rejects missing required page identity.
  The site text license and contributor attribution are attached to each
  record. `lastrevid` is reported by the same query and is stored as JSON null
  if absent. TextExtracts can use cached rendering, so the revision field
  identifies the source page revision reported with the extract. Exact
  reproduction of historical text would require revision-pinned acquisition.
- SHA-256 covers the UTF-8 text exactly as persisted. The first document wins
  on a duplicate stable ID or exact text hash within the batch. The JSON
  snapshot is versioned, written to a temporary file beside its destination
  and atomically replaced. Concurrent runs targeting the same path publish
  complete snapshots with last successful writer winning.
- The Module 1 runtime uses only the standard library. There are no runtime
  inference, database or web server dependencies. CI installs the package and
  exercises only offline tests.

## Approved target

React and TypeScript will call a Python/FastAPI backend. Native Python
orchestration will coordinate conversation persistence in SQLite, Upstash Vector
hybrid retrieval and provider-independent cloud generation. Hybrid search
combines hosted text-embedding-3-small dense embeddings and hosted BM25 sparse
retrieval using Reciprocal Rank Fusion and continuity-aware metadata filters.
Model inference stays remote. Future retrieval and response layers must
preserve the distinction between insufficient grounded evidence and technical
failure, and retain the provenance needed to display source citations.

## Module 2 records and ingestion

- **Source document v1.** Accepts the Module 1 JSON envelope and validates
  source identity, allowed source type and license, field types, timezone and
  raw UTF-8 text hash. The SQLite source record retains that raw text and
  acquisition metadata. Missing revision and section values use JSON null.
  Module 1 inputs default to `lead`. Later inputs may supply the scope and
  an explicit section name. This module does not supply missing headings
  or infer full-article coverage from article leads.
- **Canonical entity v1.** One record describes each article subject. An
  exact `enwiki` sitelink returned by `wbgetentities` yields a
  `wikidata:Q…` ID. Other records use `wikipedia:<source document ID>`.
  Enrichment can promote a source-bound identifier while preserving source
  and chunk IDs. English labels and aliases are recorded with the matched
  item ID, item revision, source link, instance-of IDs and CC0 license.
  Aliases and ambiguous names never drive identity merges. An explicit
  opening description or a supported fictional-character instance claim
  marks a character with evidence. Other kinds remain unresolved.
- **Knowledge chunk v1.** NFC normalization folds horizontal whitespace and
  preserves paragraph breaks, punctuation, case, names and diacritics.
  The tokenizer estimates one token per Unicode word run or non-whitespace
  punctuation/symbol. It is independent of any future model tokenizer and
  may count differently from hosted inference. Chunks target 200 tokens,
  prefer a paragraph boundary in the 180–220 range, fall back to a token
  boundary and advance with 35 tokens of overlap. Short leads and tails
  can be below 180. Offsets are zero-based, half-open Unicode code-point
  offsets into the normalized document. SHA-256 covers the stored passage.
  Chunk identity hashes schema version, document ID, revision, source hash,
  normalized offsets and passage hash. Identical text from separate documents
  keeps separate passage IDs and provenance.
- **Continuity evidence.** Explicit textual markers classify each passage
  as `marvel_comics`, `mcu`, `other_adaptation`, `mixed`, or
  `unresolved`. Matched wording is preserved in each labeled chunk.
  A mixed label indicates references to multiple contexts, including
  cross-media comparisons or adaptation credits. These are passage coverage
  labels. They do not assign a character to a timeline, retcon or Earth
  number. The entity stores the lead's aggregate coverage separately from
  its identity. The intentionally small vocabulary leaves unsupported
  cases unresolved, including continuities only implied by surrounding text.
- **Persistence.** The local SQLite application ID and schema version
  guard against opening unrelated databases. A write transaction serializes
  updates, including cascading removals and regeneration of changed
  records. The source fingerprint excludes the retrieval timestamp.
  Timestamp-only re-fetches leave existing logical records untouched.
  Wikidata enrichment can update a record independently. If a lookup
  produces no exact match, existing enrichment for the same source title
  is retained. A failed remote request or invalid snapshot stops before
  writing. Write failures roll back the whole batch. Merge is the
  default. Explicit pruning treats input as the complete corpus.

Module 2 reads approved Wikipedia data and requests only selected Wikidata
metadata. It does not add retrieval, embeddings, vector storage or generation.
The SQLite corpus is separate from the future conversation database.

## Module 3 cloud indexing

The primary store is the provisioned Upstash Vector hybrid index
`herbie-knowledge` (AWS Ireland). The project configuration supplied for
this index is 140,000 records, 20,000 daily requests, and 1 GB. The
authenticated SDK verified both hosted models and the dense index's
1,536 dimensions and COSINE similarity. The official SDK sends passage text
to Upstash for both OpenAI text-embedding-3-small and BM25. It needs the
Upstash REST credentials and no separate OpenAI key.
[Hosted embedding models](https://upstash.com/docs/vector/features/embeddingmodels) ·
[Index info](https://upstash.com/docs/vector/api/endpoints/info)

Upstash documents a sequence length of 8,191 tokens and can truncate
longer input. The primary adapter uses a conservative upper bound of
8,191 UTF-8 bytes for ordinary byte-level tokenizer input. Each token
consumes at least one byte, so the byte count is an upper bound and may
reject some passages that would fit. Re-chunk an over-limit passage in
SQLite before attempting sync. Metadata writes also enforce a 48 KB
UTF-8 budget. The primary adapter never loads the MiniLM tokenizer.
[Upsert data](https://upstash.com/docs/vector/api/endpoints/upsert-data)

### Index ownership and synchronization

- SQLite remains authoritative. Its durable corpus UUID binds the
  primary adapter to the private `herbie-<UUID>` namespace in the
  configured index. The sync verifies ownership and payload integrity
  before mutating records. UUIDv5 IDs derived from chunk IDs are shared
  across implementations.
- The lightweight `VectorStore` protocol lets the planner compare a
  paginated manifest and apply typed batches without provider-specific
  models. Upstash stores text as data and provenance, continuity,
  source and entity identifiers, hashes, and other record fields as
  metadata. The adapter exposes hosted hybrid querying with metadata
  filters for verification. Module 3 does not add a retrieval service.
- Exact payload matches require no fetches, writes, or embedding calls
  after reading index configuration and the manifest. Equal passage
  hashes can reuse the stored dense and sparse vectors for changes to
  provenance, revision or ownership of the passage within the corpus.
  Replacement upserts finish before deletion of stale owned IDs.
- SDK 0.8.1's HTTP transport is configured for request timeouts, sanitized
  HTTP errors and bounded Retry-After handling. The adapter polls fetch
  results after upserts and deletes, then compares the final namespace
  manifest to the expected records. If visibility or a request fails,
  rerun with the same SQLite database to reconcile. Stable point IDs
  prevent duplicated records if an ambiguous write has to be retried.
  The sync reserves the SQLite writer lock for one authoritative snapshot.
- Optional Qdrant Managed Cloud support retains its 384-dimensional
  cosine MiniLM slot and BM25 sparse IDF slot. It uses the published
  tokenizer and 256-token guard only when selected. It verifies collection
  metadata and requires acknowledged ordered writes. Its account
  provisioning is blocked on payment verification, so its verification
  remains offline and mocked.

[Upstash metadata filtering](https://upstash.com/docs/vector/features/metadatafiltering) ·
[Upstash range](https://upstash.com/docs/vector/api/endpoints/range) ·
[Qdrant hosted inference](https://qdrant.tech/documentation/embeddings/qdrant-cloud-inference/)

## Module 4 retrieval

The CLI opens the existing SQLite registry read-only and queries the owned
Upstash namespace through the retrieval extension of the vector-store
interface. It verifies configuration once per invocation. A successful CLI
search normally uses one index-info request and one hosted query. The
benchmark shares the index-info request across all configurations.

- Query normalization uses NFC and whitespace normalization. Matching uses
  longest whole-word registry spans with case and punctuation folding
  applied only to comparisons. The provider receives the normalized
  wording, including issue numbers and Earth identifiers. Unique aliases
  can append a canonical name. Shared names and unverified variant
  qualifiers retain candidate identities. Registry matches refer to the
  indexed subject and do not assign a particular timeline to a character.
- A single explicit medium can restrict metadata to that medium or mixed
  passages. Ambiguous identities, multiple detected media, and detected
  Earth identifiers suppress automatic filters. Entity IDs are not hard
  filters because they identify the article subject and do not cover
  mentions in other articles. An explicitly requested Earth filter
  matches literal identifiers in the returned candidate text. Earth-616
  does not map implicitly to MCU or Marvel Comics.
- Upstash provides dense, sparse and hybrid modes with RRF or DBSF for
  hybrid. Ranking preserves provider order and raw scores. Selection
  removes repeated IDs and exact or near-identical five-word sequences
  within the same source, revision and section. Distinct sources and
  passages that share only the ingestion overlap are retained.
- Result schema v1 retains the original, normalized and submitted
  queries, identity candidates, detected continuity, applied filter,
  provider mode and rank, passage content and provenance. Empty
  results and technical failures are distinct states. A nearest-neighbor
  result does not establish relevance, corpus support or factual
  confidence. The search CLI does not generate answers.

## Module 5 cloud generation

`LLMProvider` accepts system, user and assistant messages, an explicit
model, temperature, output-token budget, timeout and an optional object
schema. Groq, Gemini, OpenRouter and NVIDIA NIM adapters serialize their
documented REST payloads and normalize completions, usage and errors. Cloud model
inference uses fixed official HTTPS endpoints. HTTP redirects are disabled
by the CLI and evaluation runner. Gemini request keys travel in headers.
This generation interface has no tools and does not read the retrieval
corpus or persist conversation state.

- Configuration binds an explicit model to each provider and requires
  an account/model free-access confirmation for CLI or evaluation calls.
  It does not inspect billing. A key alone does not authorize inference.
  The default chain is Groq GPT-OSS 120B, OpenRouter Super VL free, then
  Gemini 3.8 Flash. Provider, model, order and fallback are configurable.
  Each target needs its own free-access confirmation. OpenRouter sends a single
  free model, forbids upstream fallback, caps prices at zero, and records
  the serving provider when the response supplies it.
- Transient timeouts, transport errors, rate limits and 5xx responses
  may be retried a bounded number of times. The adapters honor
  `Retry-After` and use Groq quota-reset headers or Gemini `RetryInfo`
  when the primary header is absent. Delays above the budget end attempts
  on that target. Explicitly configured fallback can also handle an
  unavailable model or an unreadable response. Authentication failures,
  malformed requests, safety refusals, output limits and failed local
  validation return terminal errors.
- Response schema v1 records every attempted or skipped target with its
  configured model, provider-reported model when available, latency,
  normalized error and next action. Cumulative usage adds only provider-
  reported token counts. Incomplete totals are marked explicitly because
  retries after a timeout may have consumed quota without returning usage.
- Native JSON mode sends the same schema that the local validator checks.
  Prompt JSON sends schema instructions and uses JSON syntax support
  without native schema enforcement. Both modes use a local Draft 2020-12
  object validator and block external schema references. Unknown or
  incomplete output never becomes a successful structured response.

See [provider feasibility](llm_providers.md) for published capabilities
and the separate live verification status.

## Module 6 grounded answers

`herbie-ask` reads the established SQLite registry and uses the read-only
Module 4 retrieval flow. Retrieval failure or empty evidence ends the
request before generation. The orchestration passes a bounded snapshot
to the existing Module 5 native-schema generator. It makes no new search
during generation or repair.

- Assembly visits ranked evidence in order, removes duplicate IDs and
  near-duplicates from the same source range, and retains complete
  passages that fit. Citation IDs use a per-request random prefix. The
  model receives IDs, retrieved passage text and limited scope hints.
  Source URLs, revisions, original chunks, attribution and licenses
  are kept in the application and restored from retrieval. The budget
  counts UTF-8 bytes of the JSON evidence array, including escaping,
  metadata labels and IDs. It overcounts ordinary English BPE usage
  substantially and excludes the question, instructions, schema and chat
  framing. It is a conservative evidence constraint with no claim of
  exact provider token accounting. Output uses the provider token limit.
- The fixed system instruction defines the authority boundary. Questions
  and passages are JSON data in a separate message. Role-like text inside
  an evidence string stays inside that string. The model has no tools.
  A trailing citation directive with a fabricated reference is removed
  from the generation question while the retrieval record retains it.
  Validation denies citations outside the current request and the model
  cannot provide source metadata. Valid references alone do not prevent
  semantic prompt injection or prove that the cited passage entails a fact.
- Native schema output contains atomic claim text, claim type, evidence
  IDs, unanswered question components and an answer state. Each fact
  must match a contiguous span in one cited passage. The application
  constructs answer text from validated claims and fixed status text.
  Unanswered components must be copied from the question and are displayed
  separately. Claim-bearing statuses require citations, abstentions require
  zero claims, and conflict output needs separate claims and references.
  Explicit hypotheticals can include a labeled inference anchored to a
  separate factual premise. For a standalone canon-revision question,
  absence of a revision signal in all retained evidence triggers an
  abstention. This is a conservative lexical check. Matching text can
  still omit context or concern the wrong property. The
  final envelope v1 adds resolved entities, continuity information,
  sufficiency, provenance, trusted citations, attempts, accumulated usage,
  stage timings and explicit failures.
- Generation defaults to a 2,048-token cap. The provider may charge internal
  reasoning against that same cap. An output-limit response fails closed.
  Schema or citation validation can request one fresh draft using the
  same evidence and a bounded repair instruction. Invalid draft text
  is dropped and does not reach the repair prompt or returned traces.
  Transport recovery continues to follow the frozen generation contract.
  Production request counts include retrieval attempts, generation
  attempts, repair, and fallback where used. The pilot additionally
  records its own quota pacing so it can report latency separately.

See [pilot labels, review and results](rag_evaluation.md).

## Module 7 conversational memory

`herbie-chat` uses a dedicated versioned SQLite database with its own
application ID. The knowledge store and vector index remain read-only
during a chat turn. `new` generates a UUID for the conversation. Each
turn has independently generated user and assistant message UUIDs,
stable positions and a UTC timestamp. `show` retrieves the tail of one
transcript. `delete` removes the conversation and its messages with a
foreign-key cascade. The CLI stores the user question, effective query
and scope, assistant text and status.

- Before retrieval, a read transaction captures the conversation revision
  and a budgeted suffix of user questions. Whole user contexts are
  counted as the serialized UTF-8 bytes of their effective query and
  scope. Resolution uses the newest available user turn. When the newest
  turn exceeds the budget, the resolver does not reach past it to an
  older subject. Transcript reads have a separate result-count bound.
- Registry aliases and a uniquely identified earlier subject can resolve
  pronouns. Short topic substitutions and continuity-only follow-ups
  reuse the earlier user question when its intent can be recovered.
  Explicit scope on the new turn takes priority over remembered scope.
  An independent topic starts with its own scope. A mixed earlier scope
  or ambiguous antecedent can yield a clarification without retrieval
  or generation. Resolution is deterministic and restricted to supported
  forms of follow-up. The recorded resolution exposes the effective query,
  scope and earlier user-message ID when used.
- RAG receives the effective current question and continuity filter
  through the existing entry point. It still retrieves and validates
  new passage evidence with the Module 6 schema and citation checks.
  The conversation transcript and previous assistant answers never enter
  generation as messages or evidence. The chat envelope adds conversation
  and message IDs around the same `RagResult` structure.
- Network work happens outside the memory transaction. One write
  transaction rechecks the conversation revision and inserts both
  messages. A concurrent write or deletion invalidates a stale snapshot.
  The caller can repeat the turn against the latest state. Successfully
  handled retrieval and inference failures remain visible in the transcript.
  A raised exception before persistence leaves the transcript unchanged.

The chat CLI carries Module 6's provisional provider policy. Groq is the
default. Super VL is excluded from RAG fallback pending qualification,
and Gemini is excluded while its RAG behavior is unverified. The Module 5
adapters and explicit provider selection remain available.

## Module 8 bounded orchestration

`herbie-agent` is an opt-in orchestration entry point with typed entity
resolution, continuity resolution, knowledge retrieval and source
inspection. The tools reuse the registry and existing validated corpus
reader. Source inspection reads provenance, content hashes and ranks
from validated passages already in memory. It issues no network request.

- The planner decomposes explicit multi-part questions at question
  boundaries and supported coordinated interrogatives. It plans up to
  six aspects and retains the remaining text in the final aspect if
  that limit is reached. The original question is used for generation.
  A part can inherit a single earlier subject and can narrow retrieval
  to an expressly named continuity. Unresolved identities or a
  conflicting explicit scope prompt clarification before connecting to
  the corpus.
- One initial lookup is followed by at most two additional rounds.
  Each round uses accumulated evidence to choose an uncovered subject
  or aspect. A compound question can progress from a subquestion to a
  shorter keyword refinement if coverage is still missing. The planner
  will not repeat a normalized query with the same filter and search
  settings. A failed primary lookup ends the turn. A failed supplement
  is recorded and available evidence stays usable.
- Selection reserves space for distinct aspects using subject ID, scope
  and lexical overlap. Those are relevance heuristics. Semantic support
  still depends on the retrieved text. The agent retains the first
  validated version of a repeated chunk, reports changed duplicates,
  and uses the established overlap deduplication and citation validator.
- The trace records the plan, scope, round, query, reason, outcome,
  returned chunk IDs, selected source provenance and termination reason.
  Models can propose only the existing answer schema. The adapter makes
  one search attempt per remote tool action. Its bounded namespace
  preflight is counted separately from the retrieval rounds.
- The established RAG pipeline assembles the final evidence once and
  validates claims from native schema output. A generation budget of
  at most four provider requests covers the initial draft, eligible
  fallback and validation repair. Per-request retries are disabled in
  this entry point. The original question remains the basis for answer
  generation. Focused queries are used only for corpus search.
- The optional conversation ID uses the existing SQLite turn service.
  Clarifications skip search and generation. Context resolution uses
  bounded user-authored history. Saved assistant messages stay outside
  the cited evidence. The JSON output includes the existing RAG or chat
  response together with the agent's limits and search trace.

Module 11 owns live end-to-end acceptance. GPT-OSS 120B on Groq is the
default, and the agent's automatic alternatives are limited to the
qualified Groq route.

## Module 9 FastAPI backend

The FastAPI application exposes the reusable agent runtime and SQLite
conversation service. Pydantic models define the public message,
continuity, answer, claim and citation contracts and generate OpenAPI
documentation. The response mapper retains citation references, URLs,
revision and license metadata. Provider diagnostics, effective queries,
execution traces, credentials and storage paths remain server-side.

- `/health` reports liveness. `/ready` checks the writable conversation
  store, indexed knowledge registry, read-only Upstash configuration
  and local inference setup. It sends no generation request. Missing
  readiness dependencies produce typed unavailability statuses.
- Requests without a conversation ID are stateless. Persistent turns
  reuse the bounded memory resolver and the SQLite snapshot revision
  check. Session writes are atomic. A concurrent turn that has advanced
  the same snapshot produces HTTP 409. Quota or provider failures return
  public errors before saving a turn.
- Async chat and readiness routes use bounded worker admission for
  blocking SQLite and provider operations. A timed-out worker retains
  its slot until it exits. Expiration is checked before provider calls
  and at the conversation transaction boundary. An in-flight blocking
  operation may still finish after the HTTP deadline. Conversation CRUD
  uses FastAPI's synchronous route workers. List and transcript pages
  are bounded and read their totals and records in a single snapshot.
- Provider and agent budgets remain server-owned. API clients supply a
  question and optional conversation ID and continuity. CORS origins are
  configured explicitly through environment settings. The installed
  server supports local loopback operation without extra infrastructure.

Module 11 owns live API integration verification through the final
grounded conversation path.

## Module 10 Reference-driven web workspace

The additive conversation schema upgrade runs in a SQLite transaction.
It derives legacy titles from the first recorded question and preserves
older turn text, status, timestamps and identifiers. New turns save the
public assistant metadata alongside the message pair. The persisted
projection carries claim references, citation provenance, attribution,
continuity and abstention details. It excludes the retrieval trace,
provider diagnostics and credentials. Conversational resolution still
reads only user-authored history. Renaming updates the title atomically
without inference or incrementing the turn revision.

The React and TypeScript client keeps the server transcript authoritative.
Vite serves a static shell with a same-origin development proxy. CSS
modules consume shared semantic theme tokens. The application bundles the
Gantari variable font and uses Radix Dialog for focus-managed overlays.
Wide layouts use an adjacent source panel. Compact layouts use a history
drawer and source sheet. Status and continuity labels stay visible
independently of color, and reduced-motion preferences apply to state
transitions. The client renders retrieved and generated strings as text.

The interface reconciles an uncertain chat outcome by reloading the
saved transcript. Quota errors retain the draft without retrying. Source
details can be restored from the transcript without a retrieval or
generation request. The workspace runs against the trusted local API.
Live end-to-end evaluation remains in Module 11.

## Framework-first response composition

The V2 chat path prepares a per-turn `FrameworkState` from already compiled
query context, resolved entities, trusted local registry records, retrieved
passages and visual-search outcomes. `converse()` continues to own the single
existing model call and citation validation. A context callback hands
structured entities and sourced facts to `response_framework.py` before
generation, then removes those internal records from the model payload. The
model returns ordinary narrative text; it does not design the interface or
choose components.

After narrative validation, the framework emits versioned typed blocks for
the validated narrative, resolved subjects, structured comparisons when
shared sourced facts exist, directed relationships, compact sourced facts,
visual references and structured source links. Source references are built
from trusted registry provenance. Unknown image rights remain external
references; only currently licensed Wikimedia assets can be inline eligible.
Stage outcomes distinguish not-applicable, pending, completed, unavailable
and failed. Enrichment degradation is logged separately from successful
inference and does not manufacture an answer.

The optional framework response is persisted beside V2 details, preserving
older transcript compatibility. The React transcript renders typed blocks
when present and retains the legacy Markdown path for older saved turns.
Framework-enabled turns do not expose raw model stream fragments; provider
streaming remains available internally for cancellation and transport behavior.
