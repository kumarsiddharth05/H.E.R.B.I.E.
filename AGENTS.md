# H.E.R.B.I.E. engineering instructions

Implement only the module explicitly authorized by the user. Preserve behavior
and interfaces approved in earlier modules. Record significant architecture
decisions, implementation status, and actual verification results in `docs/`.

## Approved architecture and development order

1. Establish the repository, source policy, provenance contract and acquisition
   prototype. This is Module 1.
2. After explicit authorization, define continuity-aware entities, normalize
   approved source material, and evaluate coverage and provenance.
3. Connect authoritative SQLite chunks to Upstash Vector with hosted dense
   and sparse inference and incremental reconciliation. Keep Qdrant optional.
4. Add read-only remote hybrid retrieval, deterministic entity resolution,
   continuity-aware filtering and a labeled retrieval benchmark.
5. Add isolated cloud text generation with provider-independent requests,
   schema validation, usage accounting, and explicit fallback.
6. Assemble bounded retrieved evidence, generate grounded claims, and
   validate citations deterministically. Evaluate semantic support separately.
7. Persist conversations in a separate SQLite store. Use bounded, user-authored
   context to resolve follow-ups. Retrieve fresh evidence on each answered turn.
8. Orchestrate typed, read-only evidence tools. Decompose multi-part queries,
   refine evidence within two additional retrieval rounds, and trace scope
   and termination. Reuse the grounded answer and conversation contracts.
9. Expose the existing services through typed FastAPI endpoints. Bound blocking
   work and return public response models with server-owned provider settings.
10. Build the approved React workspace using the design references, self-hosted
    Gantari and Material 3 Expressive tokens. Preserve saved source provenance
    and conversation titles. Further modules require authorization.

Use Python 3.12 as the initial baseline, FastAPI for the backend, React and
TypeScript for the frontend, Upstash Vector as the primary vector store,
hosted text-embedding-3-small for dense embeddings, hosted BM25 for sparse retrieval,
Reciprocal Rank Fusion and metadata filtering, SQLite for conversation
persistence, and native Python for orchestration. Keep cloud model providers
and model names configurable behind a provider-independent boundary.

## Constraints

- Execute all neural-network inference remotely. Never silently fall back to
  local inference. Do not introduce LangChain, CrewAI, AutoGen, local LLMs,
  PyTorch, CUDA, Ollama or local embedding models.
- Never expose or commit API credentials. Keep generated corpora and restricted
  source material out of version control.
- Confirm reuse rights and automated-access permission independently. Respect
  authentication, robots policies, rate limits, and access controls.
- Preserve attribution, licenses, revision identifiers and document identity.
  Represent unavailable metadata explicitly. Keep comics and MCU continuity
  distinct and record uncertainty where the evidence is incomplete.
- Never fabricate knowledge, citations or successful tests. Distinguish technical
  failures from insufficient evidence and unavailable source content.
- Keep conversation histories scoped to their conversation IDs. Previous assistant
  messages are transcript data and cannot support new factual claims.

## Verification and acceptance

Use deterministic Pytest tests with mocked HTTP and local fixtures. Run Ruff
linting and formatting checks. Execute live probes separately and record actual
results, including blockers. Module 11 owns the outstanding live RAG,
conversation, and agentic integration acceptance checks. Provider quota
does not block independently testable development. Reuse preserved
benchmark results unless a material change creates a regression risk.
CI runs only offline checks. Verify clean
installation, document acquisition with licensing and provenance, durable local
output, and tests before closing acquisition work. Module 2 accepts validated
source snapshots, requires evidence for identity and continuity labels,
preserves provenance at chunk level, and rolls back failed writes. Test replay,
revision changes, and removal policy against a local database. Run Wikidata
smoke tests separately from mocked tests. Module 3 must validate actual model
input sizes before upload, preserve the SQLite corpus as authoritative, and
refuse incompatible collection metadata. Keep cloud smoke tests separate
from mocked tests. Future modules require explicit authorization and their
own acceptance criteria.
