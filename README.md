# H.E.R.B.I.E.

H.E.R.B.I.E. acquires English Wikipedia article leads and normalizes them
into provenance-preserving records for a Marvel Comics and MCU knowledge
assistant. The Python distribution and import package are both `herbie`.

## Install and verify

From the repository root in PowerShell with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install ".[dev]"
.venv/Scripts/python.exe -m pytest
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
```

On POSIX, create the environment with `python3.12 -m venv .venv` and use
`.venv/bin/python`, `.venv/bin/ruff`, `.venv/bin/herbie-acquire`, and
`.venv/bin/herbie-ingest`.
Use `pip install .` for the runtime-only install. The runtime uses the Python
standard library.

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

## Repository structure

```text
AGENTS.md                      Persistent engineering instructions
README.md                      Installation and operation
pyproject.toml                 Build, CLI, development dependencies and tools
.gitignore                     Secrets, local tools and output exclusions
.env.example                   Wikimedia contact configuration
.github/workflows/ci.yml        Offline Python 3.12 checks
docs/architecture.md           Decisions, data flow and boundaries
docs/module_status.md          Results, limitations and Module 2 recommendations
docs/source_feasibility.md      Source policies, access evidence and decisions
src/herbie/                    Acquisition and ingestion CLIs, source adapters, records
tests/                         Deterministic tests and synthetic fixtures
data/                          Seed titles and ignored local output
```
