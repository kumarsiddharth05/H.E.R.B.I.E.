# H.E.R.B.I.E. architecture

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
orchestration will coordinate conversation persistence in SQLite, Qdrant Cloud
hybrid retrieval and provider-independent cloud generation. Hybrid search
combines hosted all-MiniLM-L6-v2 dense embeddings and hosted BM25 sparse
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
