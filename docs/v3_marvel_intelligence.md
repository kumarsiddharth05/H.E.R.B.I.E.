# V3 Marvel intelligence

V2 checkpoint `ae29503` is on `redesign/model-first`. V3 development is
on `redesign/marvel-intelligence-v3`. The four screenshots and Figma Make
source remain in the supplied `design/` directory. The isolated Figma copy
built with its own dependencies.

## Workspace and answer behavior

V3 reuses the Figma wordmark, robot mark, dark palette, full-bleed rail,
header proportions and centered editorial column. Inter and Newsreader are
bundled locally. The production workspace connects the shell to the original
FastAPI conversation and provider contracts. The demonstration answers,
fake provider catalog, Exploration Trail and prototype footer are excluded.

The composer stays outside the scrolling transcript. The transcript follows
new content while the reader is near the bottom. Search is a paginated
server-side title search. Settings preserve the selected theme. Regeneration
is limited to the latest answer. It runs with that turn's original question,
preceding context and continuity, and uses the currently selected provider.
SQLite replaces the assistant message in a transaction and preserves both
message IDs. A concurrent write or stale target returns a conflict.

Decide and natural-language Compose remain bounded to the selected provider.
Compose can include a Markdown headline, a clearly framed pull quote and up
to three optional contextual questions. Suggestions are stripped from the
displayed answer, stored with the turn and submitted as normal messages.
Concise and social replies have no editorial requirement. V3 sends up to
20 recent messages within a byte budget. Retrieved evidence stays separate
from conversation history. The answer parser still rejects foreign scope
markers and unverifiable citations. An omitted medium marker can leave
useful prose visible as unverified when the turn already has an explicit
matching scope marker and the unlabeled block has no conflicting scope.
Exact universe checks remain fail-closed.

Inline source numbers resolve to the same trusted retrieval records stored
with the turn. The inspector shows available revision, section, attribution
and an excerpt. Similarity and valid reference IDs do not establish factual
certainty. A Commons illustration uses a separate record and attribution.
It is optional during first-turn deep dives, selected using a single resolved
subject, and skipped for exact universe requests. An explicit medium also
requires a matching cited article. The adapter checks both the Wikipedia
free-image flag and the Commons file license, host, media type and attribution.
The app drops a missing or invalid illustration without blocking the answer.
[Commons machine-readable media metadata](https://commons.wikimedia.org/wiki/Commons:Machine-readable_data)

## Corpus

The V3 SQLite corpus combines 12 baseline Wikipedia records and 11
revision-pinned staged articles. The expansion covers Venom, hosts, the
symbiotes, connected storylines and Sony films. Ingestion validates section
hashes and preserves heading paths, revision URLs and licenses. Continuity
labels still require an explicit source marker. It avoids assigning a
specific Marvel universe to a passage on the basis of its medium.

The 425 chunks synced to a separate namespace in the existing free Upstash
index. The cloud read-back dry run reported 425 unchanged records, zero
embedding inputs and zero removals. The 36-chunk V2 corpus and namespace
were kept intact. Raw source material, local databases and credentials
remain outside Git. Duplicates are reconciled through the existing incremental
indexer.

From PowerShell in the project root with the approved source snapshots present:

```powershell
$env:PYTHONPATH = "src"
.venv-verify/Scripts/python.exe evaluation/build_v3_corpus.py --base data/wikipedia-smoke.json --baseline-db data/module2-smoke.sqlite --db data/v3-knowledge.sqlite --pack data/venom-staging-v1.json data/venom-expansion-v1.json data/venom-symbiotes-v1.json
.venv-verify/Scripts/python.exe -m herbie.index_cli --db data/v3-knowledge.sqlite --dry-run
.venv-verify/Scripts/python.exe -m herbie.index_cli --db data/v3-knowledge.sqlite --sync
npm run dev:v3
```

## Live observations

- In the first shell smoke, Groq completed two live Doom and Latveria turns
  and saved the conversation. The turns consumed 2,130 and 2,558 tokens.
  The answers carried an unverified knowledge label and had no citations.
  The diagnostic trace recorded two missing-scope drops in the opening answer.
- In the editorial replay, Groq responded to an unseen Iron Man question
  with a headline, connected analysis and three relevant suggestions
  (4,014 tokens, no authoritative citations). Changing to Cloudflare kept the
  same transcript. Its follow-up returned a lore-sized answer through the
  social route. The scope guard removed that prose and showed an abstention.
  The observed failure drove the targeted routing correction and regression.
- The independent live image probe found a CC BY-SA 4.0 Stan Lee photo through
  Wikipedia and Commons. The Doctor Doom and Spider-Man trials surfaced no
  permitted thumbnail through the same path. Comic art from the Figma export
  remains reference material. [Verified Stan Lee file](https://commons.wikimedia.org/wiki/File:Hualian_10312015_084_(cropped).jpg)

A subsequent Cloudflare replay exercised the recovered Decide-to-Compose path,
then hit the 20-second upstream timeout in Compose. The attempted replacement
was not written. V3 local startup allows 28 seconds per provider request by
default within the existing whole-turn deadline. A configured timeout still
takes precedence. The interface retains an honest loading state while bounded
generation and provenance validation complete.

The replay at the longer timeout completed Cloudflare Decide and Compose
with normal finishes. It used 3,613 tokens and persisted a prose comparison
of Tony Stark in comics and the MCU in the same turn. It remained unverified
and four blocks were rejected by the continuity guard. The final targeted
Groq publication question answered “Venom vol. 4 #3 (August 2018)” in 2,016
tokens. The indexed publication-history passage contains the issue, but the
reply still supplied no accepted citation. The availability of a relevant
passage does not qualify this live answer as grounded. Live citation
reliability, richer illustrated answers, and a ten-turn live conversation
remain open for V3 acceptance.

## Regression results

Final isolated pytest run reported 245 passed and 2 skipped. All 10
Playwright tests passed in Chrome, including desktop and mobile source
inspection in both themes and a provider switch inside one conversation.
Ruff lint, Ruff formatting and the Vite production build passed. A concurrent
suite run hit the existing strict thread-entry timing assertion during
browser and build activity. The serial rerun passed. The changed-file
credential scan found no configured credential values.

Desktop and mobile captures from a saved live Groq answer:
[desktop](../data/v3-browser/v3-iron-man-desktop.png) and
[mobile](../data/v3-browser/v3-iron-man-mobile.png).
[Isolated Figma reference](../data/v3-browser/figma-preview.png).

Browser screenshots, saved response JSON and sanitized phase diagnostics live
in `data/v3-browser/`. Provider credentials and raw HTTP integration traces
are outside reports and Git.
