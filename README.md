# H.E.R.B.I.E.

## Run the V3 workspace

From the project root, run `npm ci`, `npm --prefix frontend ci` and
`npm run dev:v3` with the local Python environment installed. Open the
local workspace and select a free provider and model in the top-right menu.
The menu lists all 17 registered routes and shows unavailable selections.
A normal substantive turn can record application qualification.
[Local workspace](http://127.0.0.1:5173)

V3 uses the expanded corpus at `data/v3-knowledge.sqlite` when present.
An explicit `HERBIE_API_KNOWLEDGE_DB` takes precedence. The V2 engine and
public transcript contracts are shared with V3, and the previous interface
is preserved on `redesign/model-first`.
[V3 implementation and verification](docs/v3_marvel_intelligence.md) · [Interface, live citations and provider checks](docs/v3_interface_and_providers.md) · [Multi-model registry and qualification](docs/v3_multi_model_inference.md) · [Inference corrections and replay](docs/v3_inference_corrective_pass.md) · [V3.1 single-call architecture](docs/v31_inference.md)

## V2 provider configuration

Run `npm run dev:v2` from the project root and open the local workspace.
Choose a provider and model in the top-right menu. You can switch routes within a
conversation, and a failed request keeps your draft. Each turn uses the chosen
route for one generation request. Python prepares the conversation context and
retrieved evidence. V2 has no automatic provider fallback.
[Local workspace](http://127.0.0.1:5173)

Groq remains the default. Groq, Cloudflare and SambaNova use local free-access
confirmation tied to the configured credential. Set `HERBIE_LLM_FREE_TARGETS`
to exact `provider:model` pairs to narrow the enabled routes. The selector
shows unavailable routes and the reason they are blocked.
[V2 provider status and configuration](docs/v2_provider_availability.md)

Use `npm run backend:v2` for the V2 API alone. The existing `npm run dev`
starts V1. To inspect V2 with inference disabled, set
`HERBIE_LLM_FREE_TARGETS=disabled-for-local-smoke` before starting it.

V2 marks unverified general knowledge and speculation in the transcript.
Inline citations open the saved source details. [V2 verification, staging and
limitations](docs/model_first_preview.md).

H.E.R.B.I.E. acquires English Wikipedia article leads, normalizes them into
provenance-preserving records and synchronizes a derived Upstash Vector index
for a Marvel Comics and MCU knowledge assistant. The Python distribution
and import package are both `herbie`.

## Install and verify

From the repository root in PowerShell with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install ".[dev,qdrant]"
.venv/Scripts/python.exe -m pytest
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
```

On POSIX, create the environment with `python3.12 -m venv .venv` and use
`.venv/bin/python`, `.venv/bin/ruff`, `.venv/bin/herbie-acquire`, and
`.venv/bin/herbie-ingest` and `.venv/bin/herbie-index`.
Use `pip install .` to install without the testing and linting tools.

## Acquire from Wikipedia

```powershell
$env:HERBIE_WIKIMEDIA_CONTACT = "your-monitored-email@your-domain.example"
.venv/Scripts/herbie-acquire.exe --seeds data/seeds.txt --output data/wikipedia.json --timeout 10 --retries 2
```

Replace the example contact with your monitored address or contact URL. The
client sends it in its User-Agent. `--contact` overrides the process environment.
`.env.example` documents the variable. The shell supplies it at runtime.

Use a UTF-8 title file with up to 15 unique English Wikipedia titles, one per
line. Blank lines and lines starting with `#` are ignored. Generated JSON
under `data/` is ignored by Git. A run with at least one document atomically
replaces its target snapshot, including on partial success. Give separate runs
unique output paths to retain separate snapshots. An all-failed run leaves a
previous snapshot intact. Exit code 0 indicates no acquisition failures,
1 indicates acquisition or write failure, and 2 indicates invalid CLI input.

## Normalize and ingest

Use the saved Module 1 snapshot or replace the input path with a fresh
acquisition snapshot:

```powershell
.venv/Scripts/herbie-ingest.exe --input data/wikipedia-smoke.json --db data/knowledge.sqlite
```

Add `--wikidata-title` once per exact English Wikipedia title to fetch a small
batch through Wikidata. Set `HERBIE_WIKIMEDIA_CONTACT` as above or pass
`--contact`.

```powershell
.venv/Scripts/herbie-ingest.exe --input data/wikipedia-smoke.json --db data/knowledge.sqlite --wikidata-title 'Doctor Doom' --wikidata-title 'Spider-Man' --wikidata-title 'Thor (Marvel Comics)' --wikidata-title 'Scarlet Witch'
```

Ingestion merges by source ID and preserves documents omitted from the
input. Use `--prune` only with a complete snapshot that should replace corpus
membership. It deletes all omitted records, including on an explicitly
empty snapshot. Acquisition can produce a partial snapshot, so check its
exit status and counts before using that option.

The CLI reports new, modified, unchanged, removed and enrichment-only
updates as JSON. The SQLite file holds versioned JSON payloads in
`documents`, `entities`, and `chunks`. Replay without Wikidata flags runs
offline and retains previously matched Wikidata metadata for the same title.
Generated SQLite files under `data/` are ignored. The documented smoke
corpus contains article leads with unknown section headings. See
[architecture](docs/architecture.md) for record and provenance semantics.

## Validate and index with Upstash Vector

Use the provisioned hybrid index. Set `UPSTASH_VECTOR_REST_URL` and
`UPSTASH_VECTOR_REST_TOKEN` in the process environment or in the ignored
project-root `.env`. Process variables take precedence. The token needs read
and write access for sync. Upstash provides both embeddings without a
separate OpenAI key.

```powershell
.venv/Scripts/herbie-index.exe --db data/module2-smoke.sqlite --dry-run
.venv/Scripts/herbie-index.exe --db data/module2-smoke.sqlite --dry-run --remote
.venv/Scripts/herbie-index.exe --db data/module2-smoke.sqlite --sync
.venv/Scripts/herbie-index.exe --db data/module2-smoke.sqlite --sync
```

Offline preview validates inputs without network calls or writes. Remote
preview also reads the index configuration and current delta. Sync uses
the corpus-owned namespace returned in the JSON report. An unchanged
36-chunk replay reports `unchanged: 36` and zero embedding inputs, upserts
and deletions. If a sync is interrupted, rerun it with the same SQLite
database. Keep the database and its ownership ID together when moving or
backing up the corpus. The cloud index receives approved passage text plus
license and attribution metadata.

For optional Qdrant Managed Cloud support, install `.[qdrant]`, set
`HERBIE_QDRANT_URL`, `HERBIE_QDRANT_API_KEY`, and `HERBIE_QDRANT_COLLECTION`
in the process environment, and pass `--provider qdrant` to the same CLI.
The development install above includes both adapters so the full regression
suite can run offline.

## Search the indexed corpus

```powershell
.venv/Scripts/herbie-search.exe --db data/module2-smoke.sqlite "Who plays Spider-Man in the MCU?"
.venv/Scripts/herbie-search.exe --db data/module2-smoke.sqlite --json --continuity marvel_comics "Who created Thor?"
```

The CLI uses the Upstash settings described above and opens SQLite in
read-only mode. By default it requests 20 hybrid RRF candidates and
returns up to six passages. Use `--candidates`, `--limit`, `--mode`
(`hybrid`, `dense`, `sparse`) and `--fusion` (`rrf`, `dbsf`) to compare
behavior. An explicit medium filter retains mixed passages. An
`Earth-<number>` filter checks literal mentions among the candidates.
It does not assert that the entire passage belongs to that universe.
The versioned JSON distinguishes `ok`, `empty`, and `technical_failure`.
Scores express provider ranking and are not factual confidence.

Run the separately opted-in live integration test or the labeled benchmark:

```powershell
$env:HERBIE_LIVE_SEARCH = '1'
.venv/Scripts/python.exe -m pytest -q tests/test_retrieval.py -k live_search
Remove-Item Env:HERBIE_LIVE_SEARCH
.venv/Scripts/python.exe evaluation/run_retrieval.py --output data/retrieval-benchmark-v1.json
```

The benchmark uses the saved 36-chunk corpus and requests all four retrieval
configurations. See [benchmark results](docs/retrieval_benchmark.md) for
scope and limitations.

## Generate with a cloud LLM

The `herbie-llm` CLI supports Groq, Gemini, OpenRouter and hosted NVIDIA NIM.
In the ignored project-root `.env` or process environment, set the
provider's key and model from
[the environment template](.env.example). Set
`HERBIE_LLM_FREE_TARGETS` to the exact `provider:model` pairs you have
confirmed are covered by accounts with free API access. Unconfirmed
targets are rejected before any generation request. OpenRouter requires
an explicit `:free` model ID and enforces a zero-price route.
The default order is Groq GPT-OSS 120B, OpenRouter Nemotron 3.5 Super VL
free, then Gemini 3.8 Flash. Set `HERBIE_LLM_PROVIDER` or pass `--provider`
to override the primary. An explicit
`--model` overrides only the primary model. Use
`HERBIE_LLM_PROVIDER_ORDER` and opt in with `--fallback` or
`HERBIE_LLM_FALLBACK=true` to enable ordered fallback when overriding the
default selection. `--no-fallback` disables fallback. Eligible technical
failures and provider changes are recorded in the response.

```powershell
.venv/Scripts/herbie-llm.exe --provider groq --model openai/gpt-oss-120b --json "Return the word LANTERN."
.venv/Scripts/herbie-llm.exe --provider gemini --model gemini-3.8-flash --schema path/to/schema.json --structured native --json "Extract the requested fields."
.venv/Scripts/python.exe evaluation/run_llm.py --smoke
.venv/Scripts/python.exe evaluation/run_llm.py --output data/llm-evaluation-v1.json
```

With `--schema`, supply a JSON Schema whose root type is object.
`--structured prompt` adds schema instructions and requests JSON syntax.
Native mode sends the schema to the provider. Both require local
validation. Use a JSON `--messages` file for caller-supplied turns with
`role` and `content`. Optional leading system messages are followed by
alternating user and assistant turns ending with a user message. Each
request is stateless. `--json` includes status, attempts, model,
latency, token usage with a completeness flag, and validation errors.
See [provider feasibility and evaluation](docs/llm_providers.md).

## Ask a grounded Marvel question

Groq GPT-OSS 120B is the default RAG model. Super VL and Gemini remain
available for explicit evaluation. Automatic RAG fallback excludes Super
VL pending qualification and Gemini pending RAG verification. See the
[provisional evaluation status](docs/module_status.md).

`herbie-ask` uses the indexed SQLite corpus, hosted Upstash hybrid search,
and the configured cloud LLM. It cites only passages actually supplied to
the model and validates each factual answer span against its cited passage.
Partial answers list the question components the evidence leaves open.
The CLI can also return an abstention or a technical failure. The structured result includes identity
and continuity resolution, claims, evidence, citations, stage latency,
request counts and reported token usage.

```powershell
.venv/Scripts/herbie-ask.exe --db data/module2-smoke.sqlite "What issue introduced Doctor Doom?"
.venv/Scripts/herbie-ask.exe --db data/module2-smoke.sqlite --continuity mcu --json "Who plays Thor in the MCU?"
```

Use `--context-tokens` and `--output-tokens` to set the evidence and
generation budgets. The default completion cap is 2,048 tokens, including
reasoning when counted by the provider. The evidence budget uses serialized UTF-8 bytes as
a conservative proxy. `--repairs 0` disables the single validation repair.
`--no-fallback` runs the selected provider alone. Use the same Upstash and
free-access LLM settings as `herbie-search` and `herbie-llm`. The default
database is `data/knowledge.sqlite`. The pilot snapshot uses a separate
database shown above. Citation integrity checks and pilot semantic review
are described in the [grounded evaluation](docs/rag_evaluation.md).

## Continue a conversation

`herbie-chat` keeps a local SQLite transcript. Create a conversation, keep
its ID, then use that ID when asking follow-up questions or reading the
transcript. The chat CLI uses the same RAG defaults and fresh corpus
evidence for each answered turn.

```powershell
$conversationId = .venv/Scripts/herbie-chat.exe new
.venv/Scripts/herbie-chat.exe ask $conversationId "Who plays Thor in the MCU?"
.venv/Scripts/herbie-chat.exe ask $conversationId "What was his first appearance?" --json
.venv/Scripts/herbie-chat.exe show $conversationId --limit 20
.venv/Scripts/herbie-chat.exe delete $conversationId
```

The conversation database defaults to `data/conversations.sqlite`.
Use `--memory-db` before the subcommand to select another SQLite store.
Use `ask --knowledge-db` to select the indexed knowledge database. For
example, the pilot knowledge snapshot is `data/module2-smoke.sqlite`.
`--history-turns` and `--history-bytes` bound the user-question context
used for resolution. They default to eight turns and 4,096 serialized
UTF-8 bytes. `--continuity` supplies a scope for the current turn.
Ambiguous follow-ups return a clarification. Saved assistant answers
are available through `show` and are excluded from new evidence and prompts.
Deletion removes the selected conversation and all its stored messages.

## Use bounded evidence planning

`herbie-agent` breaks explicit multi-part questions into searchable
aspects. It can refine uncovered aspects within their continuity scope
before sending a combined evidence snapshot to grounded generation.
Unresolved subjects and conflicting scopes can prompt clarification
without contacting the corpus. Use `--json` to see the plan, search
rounds, source provenance, termination reason and validated citations.

```powershell
.venv/Scripts/herbie-agent.exe --knowledge-db data/module2-smoke.sqlite --json "What artifacts do Thor and Doctor Doom use in Marvel Comics?"
$agentConversation = .venv/Scripts/herbie-chat.exe new
.venv/Scripts/herbie-agent.exe --conversation-id $agentConversation "Who plays Thor in the MCU?"
.venv/Scripts/herbie-agent.exe --conversation-id $agentConversation --json "What was his first MCU appearance?"
```

Create the conversation with `herbie-chat new` before using its ID. The
agent defaults to one corpus search, at most two additional rounds,
and three generation requests.
`--max-searches` and `--max-generation-requests` configure their bounds.
The generation count includes fallback and repair. `herbie-ask` and
`herbie-chat` retain their existing single-retrieval entry points.
Outstanding live evaluations are tracked in
[Module 11 acceptance](docs/module_status.md#module-11--final-integration-acceptance).

## Run the local workspace

Use Node.js 22.12 or later and the [project Python environment](#install-and-verify).
The root scripts reuse `.venv-verify` when present, followed by `.venv`.
Install the locked Node dependencies from the repository root.

```powershell
npm.cmd ci
npm.cmd --prefix frontend ci
npm.cmd run dev:offline
```

Open [H.E.R.B.I.E.](http://127.0.0.1:5173). Both servers log to the
same terminal with `api` and `web` prefixes. Press **Ctrl+C** to stop both.
If either server exits, the launcher stops the other and reports the
first exit's success or failure.
Use `npm.cmd` in Windows PowerShell or `npm` in other shells.

| Root command | Purpose |
| --- | --- |
| `npm run dev` | Start the V2 expanded-corpus backend and Vite with verified Groq as the manual primary |
| `npm run dev:offline` | Start the V2 workspace without hosted retrieval or inference |
| `npm run backend` | Start only the V2 expanded-corpus backend with verified free Groq inference |
| `npm run backend:offline` | Start only the V2 expanded-corpus backend offline |
| `npm run frontend` | Start only Vite on port 5173 |
| `npm run build` | Build the frontend into `frontend/dist` |
| `npm test` | Run Pytest and the mocked Playwright suite |

Use the online startup commands after confirming free quota for the selected
provider. The default `dev` command uses the existing server-side `GROQ_API_KEY`
or `GROQ_GPT_OSS_120B_API_KEY` for GPT-OSS 120B with automatic fallback disabled.
Starting either mode sends no inference requests. The default launcher selects
the V2 engine and expanded corpus, binds to loopback, and accepts local Host
names only. Offline mode deliberately disables chat inference; it is for
checking layout, saved conversations and local API behavior.

Install Playwright's browser once before running the full regression suite.

```powershell
npm.cmd --prefix frontend exec -- playwright install chromium
npm.cmd test
```

To use an existing Chrome installation, set
`HERBIE_BROWSER_CHANNEL=chrome` before running the tests.

## Local API reference

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Process liveness |
| `GET /ready` | SQLite, Upstash metadata and local inference configuration |
| `POST /api/v1/chat` | Grounded answer, clarification or abstention |
| `POST /api/v1/conversations` | Create an empty conversation |
| `GET /api/v1/conversations` | List conversations with `limit` and `offset` |
| `GET /api/v1/conversations/{id}` | Read one conversation and a page of messages |
| `PATCH /api/v1/conversations/{id}` | Rename a conversation with a `title` field |
| `DELETE /api/v1/conversations/{id}` | Delete the conversation and its messages |

OpenAPI JSON is served at `/openapi.json`, with interactive documentation
at `/docs`. A chat request contains `message` and optional `continuity`
and `conversation_id`. Omitting the ID runs a stateless turn. Message
offsets count back from the newest message, and each page displays its
messages in chronological order. API errors use an `error` object with a
code, a public message and optional validation locations. Quota, timeout,
and stale-conversation failures return HTTP 429, 504, and 409 respectively.

Set API database paths, timeouts, in-flight limits and specific CORS
origins through the settings in [the environment template](.env.example).
`/ready` returns 503 for unavailable dependencies. Its inference check
verifies configuration without generating text or checking live quota.
With offline mode, the knowledge and conversation stores can be ready
while hosted dependencies report unavailable.
[Local operations and deployment](docs/module11_operations.md)

Open [the local workspace](http://127.0.0.1:5173). Vite proxies
`/api` to FastAPI on port 8000. The production build uses a same-origin
`/api` by default. For a separate API origin, set `VITE_API_BASE_URL` before
building and configure the exact browser origin in
`HERBIE_API_CORS_ORIGINS` on the backend.

The workspace supports system, light, and dark appearance and serves
Gantari locally. It creates a saved conversation when the first question
is sent. The first question supplies a deterministic title, which can be
renamed directly. Saved assistant turns restore claim references, source
details, attribution, continuity and response status. Existing transcripts
retain their text and status and have no archived citation details.

V2 responses can also carry a versioned framework composition. The client
renders validated narrative, resolved Marvel subjects, sourced facts and
relationships, and eligible visual references as typed components. Older
saved responses without framework data continue through the Markdown renderer.

Set `HERBIE_SCREENSHOT_DIR` to an absolute path to save desktop and
mobile captures from the mocked browser suite.

## Repository structure

```text
AGENTS.md                      Persistent engineering instructions
README.md                      Installation and operation
pyproject.toml                 Build, CLI, development dependencies and tools
package.json                   Root development, build and test commands
.gitignore                     Secrets, local tools and output exclusions
.env.example                   Source, cloud provider and API settings
.github/workflows/ci.yml        Offline Python 3.12 checks
docs/architecture.md           Decisions, data flow and boundaries
docs/module_status.md          Module results, limitations and integration acceptance
docs/source_feasibility.md      Source policies, access evidence and decisions
src/herbie/                    Knowledge pipeline, grounded agent, conversations and API
frontend/                     React workspace and Playwright checks
tests/                         Deterministic tests and synthetic fixtures
data/                          Seed titles and ignored local output
```
