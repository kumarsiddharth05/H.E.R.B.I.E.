# H.E.R.B.I.E.

Module 1 provides a small, auditable Wikipedia acquisition CLI and a documented
assessment of Marvel Comics and MCU knowledge sources.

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
`.venv/bin/python`, `.venv/bin/ruff`, and `.venv/bin/herbie-acquire`.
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
src/herbie/          CLI, snapshot persistence and Wikipedia adapter
tests/                         Deterministic tests and synthetic fixture
data/                          Seed titles and ignored local output
```
