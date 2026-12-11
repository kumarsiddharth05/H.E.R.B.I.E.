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
