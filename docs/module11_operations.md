# Module 11 checkpoint and local operations

Module 11 is provisionally complete for local handoff. The final live
Groq qualification remains open. The Cloudflare adapter is available
for explicit selection and stays outside automatic fallback.

## Local startup

Use PowerShell in two terminals. The existing Windows verification
environment and frontend dependencies can be reused. For a fresh
backend environment, install the project in Python 3.12 using the
[installation instructions](../README.md#install-and-verify) and use
that environment's Python executable.

**Backend**

```powershell
Set-Location -LiteralPath 'C:\Users\Admin\Desktop\User\Project\Marvel AI Agent'
$env:PYTHONPATH = 'src'
.venv-verify/Scripts/python.exe -m herbie.local_api --offline
```

**Frontend**

```powershell
Set-Location -LiteralPath 'C:\Users\Admin\Desktop\User\Project\Marvel AI Agent\frontend'
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [H.E.R.B.I.E.](http://127.0.0.1:5173).
Vite proxies requests to FastAPI on port 8000. Use `npm.cmd ci` in
the frontend directory when dependencies need installing. The launcher
uses `data/module2-smoke.sqlite` on this checkout because the default
database is absent. `HERBIE_API_KNOWLEDGE_DB` can select another
indexed corpus. `HERBIE_API_CONVERSATION_DB` controls the separate
conversation store.

The offline mode supports UI navigation, message history, conversation
management and local clarification without consuming hosted quota.
The process health endpoint remains available, and readiness reports
the hosted dependencies as unavailable. After establishing free
Groq quota, stop the backend and use the following command in the same
backend terminal.

```powershell
.venv-verify/Scripts/python.exe -m herbie.local_api --use-verified-groq
```

That command uses the existing `GROQ_API_KEY` or
`GROQ_GPT_OSS_120B_API_KEY` only in the backend process. It selects
Groq GPT-OSS 120B, permits only that confirmed-free pair, and turns
off fallback. Starting the services sends no inference requests.
Check [liveness](http://127.0.0.1:8000/health) or the
[API contract](http://127.0.0.1:8000/openapi.json) without generation.
`/ready` checks the configured vector index and local inference
configuration. It does not establish remaining Groq token quota.

## Security review and deployment readiness

- The local launcher binds to loopback and rejects non-local Host
  names. Provider secrets stay on the backend. The frontend receives
  public answer and citation fields. Source links accept HTTP or HTTPS
  and generated text renders as text. Credentials, system prompts, retrieval
  traces and debug errors are excluded from public responses.
- Conversation routes share the configured SQLite store and rely on
  a trusted operator. This build has no user authentication or
  per-user authorization. Public or multi-user deployment requires
  authentication, conversation ownership checks and abuse controls.
  CORS controls browser access to responses and should stay limited to
  the exact origins in use.
- A private deployment can serve `frontend/dist` from a static host
  or reverse proxy and forward same-origin `/api` to the backend.
  Terminate TLS at that boundary. Use a persistent directory for the
  conversation database, back it up with SQLite's backup facility,
  and deploy the matching indexed knowledge snapshot separately. Keep
  the backend on a private interface and use distinct health and
  readiness probes. Vite development and preview are local tools.
  [Vite static deployment](https://vite.dev/guide/static-deploy.html) ·
  [FastAPI TLS proxy guidance](https://fastapi.tiangolo.com/deployment/https/)
- The GitHub workflow runs Python checks and a Vite build plus mocked
  Playwright tests. It uses no hosted inference credentials. The
  checkpoint was verified locally. The updated hosted workflow has
  not run as part of this handoff.

The local loopback smoke test verified Host rejection, Vite proxying,
offline readiness, saved clarification, offline grounded-query
handling and conversation deletion. The offline suite passed 222
Python tests with two opt-in live tests skipped, and seven Chrome
Playwright tests. Ruff lint, formatting and whitespace checks passed.
The production frontend build
completed, and a clean-source Python wheel contained the launcher and
excluded the retired package name, environment files and SQLite stores.
Build releases from a clean checkout to avoid carrying stale build
outputs into a wheel.

The installed Python environment passed dependency consistency checks.
The public OSV batch lookup returned no advisories for the 50
third-party packages checked. The npm advisory lookup returned no
findings for the locked frontend dependencies. These are point-in-time
checks of the working dependency versions. [OSV API](https://google.github.io/osv.dev/api/)

## Verification artifacts and recovery

The ignored local archive `data/module11-verification-checkpoint-v1.zip`
preserves 17 artifacts, including both Groq holdout attempts, the live
API trace, both Cloudflare diagnostics, the original Cloudflare
qualification, the completed Groq cases, and their frozen labels and
reviews. [The checkpoint manifest](../evaluation/module11_checkpoint_v1.json)
contains its SHA-256, each member digest and the ordered 16-case queue.
The archive and originals stay outside Git because they contain saved
evidence and request traces. The local archive matched its members
byte-for-byte and had zero exact matches against configured credentials.

After quota recovery, verify the partial artifact against the manifest
and copy it to a new path. Invoke `evaluation/run_rag.py --resume` on
that copy with the original fixture, 6,000-byte context, 2,048 completion
tokens, `--max-requests 16`, and a verified `--token-budget`. The
21 already recorded rows retain their outcomes, including the HTTP 429.
The 16-case cap preserves the original 39-request bound. Run the claim
review on the new artifact once it finishes. Use the same scoring and
thresholds documented for the pilot.
[Frozen rubric and runner](rag_evaluation.md#reproduction)
