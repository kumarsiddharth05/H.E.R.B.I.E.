# Model-first preview

The original engine remains the default. Snapshot `42fb134` is the V1 reference.
The V2 opt-in shares the existing API, read-only retrieval, free-target checks
and SQLite transcript store. Conversation metadata is additive. An older
transcript continues to render with the original claim and citation format.

## Initial preview design

The active contract is described in the [hardening section](#natural-language-compose-hardening).
The following bullets describe the initial V2 checkpoint.

1. Decide with GPT-OSS 120B and native JSON Schema. The model sees the latest
   turn, the bounded transcript and advisory registry candidates. It can reply
   immediately or propose up to three distinct read-only searches.
2. Search the existing index only if requested. The executor honors the
   selected continuity, aggregates ranks across searches and deduplicates
   excerpts. SQLite still owns source identity and indexing state.
3. Compose from up to six excerpts in one further native-schema request.
   Missing or unavailable sources are disclosed. Each natural paragraph carries
   a basis. The model may use unverified general knowledge or explicitly
   speculative reasoning. History is presented separately from excerpts.
4. Verify the JSON shape, request-local IDs and explicit scope labels. Trust
   citation metadata only from validated retrieval records, and drop
   attribution if a reference is unknown or its continuity cannot support the
   explicit label. Render exclusively from the segments that passed these
   checks. Ambiguity remains a valid outcome. Invalid structure fails closed.
5. Persist the user turn, answer and metadata together against the original
   conversation revision. A simultaneous revision change or elapsed deadline
   prevents a stale turn from being stored.

An evidence ID proves reference integrity. The model labels evidentiary basis.
Semantic support, factual correctness, model-applied continuity and prompt
injection resistance still require transcript review. A supported status in the
V2 compatibility envelope means the segments have vetted reference IDs. A
named Earth cannot be attributed through a medium label alone. The current
corpus lacks verified chunk-level universe membership.

Each turn allows at most two hosted inference requests, with ceilings of
1,280 Decide and 2,048 Compose output tokens (including provider-side
reasoning when counted). The last six messages are limited to 750 UTF-8 bytes
each and 3,000 bytes total. Excerpt text is capped at 5,200 UTF-8 bytes.
These sizes bound input material. Provider tokenization and hidden schema
overhead vary. Upstream and request deadlines remain enforced. The app records
provider-reported total tokens when available. The single-process guard
serializes turns for each provider and uses known Retry-After or a 60-second
cooldown when the provider does not expose a reset. It never retries or
switches providers automatically. Provider availability in the UI describes
configuration; daily quota is established outside the app.

## Conversation verification

V1 baseline evidence includes the owner’s screenshots. The message “hi” was
classified outside the corpus. The Venom exploration returned “enemies
Doctor Octopus, the Green Goblin, and Venom” with a Spider-Man citation.
The next attempt displayed a quota error and retained the draft. The archived
[V1 evaluation](../evaluation/rag_review_v2.json) remains applicable to its
original factual benchmark and labels.

The following turns went through the V2 FastAPI handler with scripted model
responses and mocked vector retrieval. Latency and token fixtures in these
tests do not measure model performance.

| User message | Saved answer or API outcome | Hosted calls simulated |
| --- | --- | ---: |
| hi | Hey! What corner of Marvel should we explore? | 1 |
| let's go into rabbit hole of venom | Start with Eddie Brock, Venom’s original host. [Hosts] The uneasy partnership is a good lens for reading Venom. [unverified general knowledge] | 2 |
| And what about him there? [MCU] | I couldn’t establish his MCU appearances from my sources. | 2 |
| What if the host and symbiote disagreed? | Imagine the bond as a negotiation over who is in control. [speculation] | 1 |
| How about the other one? | Which host or adaptation do you mean? | 1 |
| What does the source say? [fabricated ID supplied by mock] | An unverified account. [general, no citation] | 1 |
| Tell me more about Venom [lookup unavailable] | I can give a general overview of the topic. [general, lookup unavailable] | 2 |
| Who won Wimbledon yesterday? | I specialize in Marvel. Is there a Marvel rivalry you’d like to explore? | 1 |
| What can you do? | I can help you explore Marvel and tell you where my information comes from. | 1 |
| What about Earth-999999? | I don’t have evidence to identify that universe. | 1 |

Offline verification passed 231 Python tests with two live tests skipped,
all eight browser tests, Ruff lint and formatting, and the production build.
A Windows launch with hosted inference disabled returned a healthy API,
served the Vite frontend, and exposed V2 capabilities through the frontend proxy.

The two-call transcript fixture reports 200 simulated tokens. There is no live
V2 model comparison or rubric score yet. Current free quota was not confirmed,
so no inference was sent during this preview. The validation fixtures cover
structural behavior. They cannot establish greeting quality, reliable depth,
semantic citation support, or sustainable quota in production.

The [product evaluation set](../evaluation/model_first_v1.json) has 42 cases
because the brief’s category counts sum to 42. It preserves the given category
counts, with 32 development and 10 holdout cases. The fixture records the
scoring dimensions and manual audit methodology. The holdout was never
replayed. V1 extractive and deterministic planning tests stay with the V1
engine. V2 replaces those behavior expectations with model-decided lookup,
paraphrase with vetted references, separately labeled general knowledge and
speculation, and bounded conversational context. Shared infrastructure
regressions stay in place.

## Venom topic pack

The official interfaces returned four pinned Wikipedia articles across 106
prose sections and four matching CC0 Wikidata records. Wikimedia revision
links, contributor attribution, CC BY-SA labeling, section paths, text hashes
and explicit textual continuity hints are in the ignored
`data/venom-staging-v1.json` file. Unmarked sections retain unresolved continuity.
Section labels are hints pending review. Lists, tables, images and references
are omitted. Coverage is limited to extracted prose from these revisions.
[MediaWiki Parse](https://www.mediawiki.org/wiki/API:Parsing_wikitext) ·
[Wikidata API](https://www.mediawiki.org/wiki/API:Presenting_Wikidata_knowledge) ·
[Wikimedia API etiquette](https://www.mediawiki.org/wiki/API:Etiquette).

| Wikipedia article | Revision | Sections | Wikidata |
| --- | ---: | ---: | --- |
| Venom (character) | 1386322883 | 37 | Q1621261 |
| Eddie Brock | 1386311905 | 23 | Q2604715 |
| Symbiote (comics) | 1387002897 | 24 | Q2911641 |
| Carnage (character) | 1390982998 | 22 | Q1753328 |

A first local relevance check ranked sections by distinct query words (two
points per heading hit and one per body hit, ties in original order). The
preselected Agent Venom and Cletus Kasady sections ranked first. Symbiote
biology tied for first and appeared first. The preselected Eddie Brock Toxin
section ranked seventh for “Anti-Venom Toxin Eddie Brock.” This checks local
discoverability. Hosted hybrid retrieval and scholarly/continuity review
are required before indexing this pack into production. The app still uses
the existing 36-chunk index.

To refresh the public-only stage after setting `HERBIE_WIKIMEDIA_CONTACT` to
your email or contact URL:

```powershell
node scripts/python.mjs -m evaluation.stage_venom
```

## Cloudflare follow-up and transcript hardening

Owner testing confirmed a multi-paragraph Doctor Doom answer through the
Cloudflare preview. The local SQLite transcript contains that V2 response
and no subsequent V2 greeting. The reported error text matches the 502
generation branch, which runs before the conversation write. The original
provider output, schema failure detail, and validation stage were not
retained, so the precise cause of that request cannot be determined.

When Decide produces invalid structured output, hits its output limit, or
returns a reply with no segments, V2 can use the remaining call to compose
from conversation context with no retrieved excerpts. A lookup decision
with no usable searches also uses a single Compose call. All responses
still undergo native schema validation and continuity and reference
checks. Verification failure still leaves the transcript unchanged. No
new retry on quota, billing, authentication, or explicit provider refusal
was introduced. Optional metadata is trimmed or omitted when unusable.

V2 displays CommonMark in answer segments and keeps links and images
out of model-generated Markdown. Inline references retain the source
inspector. Basis labels appear once per adjacent run, including removal of
a repeated heading at the beginning of a segment.

V2 logs a random reference, phase, normalized outcome, and available
latency, token and HTTP status metadata in
`data/conversations.v2-diagnostics.jsonl` for the default configuration.
With a custom transcript database, the log sits alongside that database.
One local backup is retained after rotation at 256 KiB. Logs exclude
prompt, answer, source and provider error text, conversation identifiers,
and credentials.

The staging expansion retrieved 39 prose sections across three additional
revision-pinned articles and three exact Wikidata sitelink matches.
These are in `data/venom-expansion-v1.json`. The separate expansion added
Venom (2018 film) at revision 1390720006, Venom: Let There Be Carnage at
1376601569, and King in Black at 1385086231. The existing retrieval index
was unchanged. Run the staging command with `--expand` to reproduce the
acquisition against current revisions.

## Cloudflare incident a8724c48c3c3

The saved trace identifies two provider completion-limit events. Decide stopped
after 10.06 s with 1,974 total tokens at the 1,280 output cap. Its existing
recovery called Compose without lookup. That call also stopped at the output
limit after 19.96 s with 2,579 total tokens at the 2,048 output cap. Neither
result reached schema validation, evidence verification or persistence. The
original logs recorded total tokens only. They do not establish the split
between reasoning and visible output or whether any partial text was emitted.

Decide now has its own short instruction set, and the Cloudflare V2 route
requests low reasoning with bounded caps of 2,048 tokens for Decide and 3,072
for Compose. The two-call limit and strict validation stay in place. The
V2-only effort setting is sent through the existing Chat Completions adapter.
The provider may omit the reasoning token breakdown. Diagnostics now record
the recognized finish reason, whether completion text was present, the
reported input/output/reasoning/total counts, the requested cap and effort,
and a sanitized validation keyword when JSON validation fails.
[Workers AI GPT-OSS 120B model documentation](https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/).

The separate greeting used Cloudflare successfully. Its saved response text
was a friendly invitation and the model's Decide intent was `clarify`.
V2 directly converted that intent to an abstention and the shared renderer
displayed it. V2 now requires two concrete, distinct interpretations before
presenting a clarification badge. Older V2 transcripts without those choices
display their reply without the badge. V1 status behavior remains intact.

## Natural-language Compose hardening

The active V2 contract uses three mutually exclusive routing shapes. A reply
contains short prose, a search contains queries plus a focus and
an answer-depth hint, and clarification contains prose and concrete choices.
Compose produces Markdown directly. The two-call limit includes recovery.
Routing uses 640 output tokens at low effort. Compose uses 672 for brief
questions, 1,152 for standard answers, and 1,792 at medium effort for complex
analysis. Brief retrieval supplies up to two excerpts and standard retrieval up
to six. Groq uses its Chat Completions reasoning effort and hides reasoning
text. Cloudflare sends effort on its own Workers AI Chat Completions adapter.
[Groq reasoning docs](https://console.groq.com/docs/reasoning) ·
[Cloudflare model docs](https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/).

Each Compose block may carry a basis, scope and request-local evidence IDs.
Missing basis defaults to unverified. The parser removes unknown citations
and generated links, splits oversize blocks, and drops empty or conflicting
continuity blocks. Citation metadata comes from the retrieved passage. A
citation ID alone does not establish semantic support. Truncated final text
can be saved with a visible incomplete indicator and a continuation prompt.
A truncation containing only reasoning or unusable final text remains an
error. Historical structured citations still render. Browser storage retains
the explicit provider choice. The fallback gate stays disabled in V2.

Incident 74746cb506f8 proved that the original Compose output completed and
passed JSON Schema, then the application rejected a segment with the combined
`invalid_text` code. The old trace cannot recover whether that segment was
blank, oversize or had a reference-like marker. The same conversation had
previously repeated Decide because an external live replay reserve denied
the Compose request after Decide had run. The later replay reserved against
the whole turn before sending Decide and additionally checked the actual
phase requests. Neither hardened live turn duplicated Decide. V2 itself
makes no automatic retry after a budget or provider failure.

### Bounded Cloudflare evaluation

The existing greeting was reused, preserving “Hey there! How's it going?
Anything Marvel-related on your mind today?” without a clarification badge.

- **Pepper Potts exploration:** The app persisted a partial Markdown overview
  with **no citations** and general/unverified basis. Decide reported
  `stop` at 317 input and 107 completion tokens (2.12 s). Compose
  reported `length` at 1,631 input and 1,152 completion tokens (18.29 s).
  End to end took 23.24 s. The output offered distinct comics and film
  sections, but included precise unsupported claims about issues and scenes.
- **“How did she become Rescue?”** The model correctly understood “she” as
  Pepper and replied that “Tony built her a suit, Pepper chose to wear it,
  and the world got a new hero—Rescue.” The unverified issue/date details
  in the saved answer conflict with the preceding turn's details. Decide
  emitted this lore via its reply branch, without Compose. It stopped
  at 560 input and 479 completion tokens (9.15 s, 9.69 s end to end).
  This exposed a routing-label defect. The final code downgrades
  multi-paragraph or oversized direct replies to unverified general knowledge.

A subsequent greeting returned “Hey! How can I help you today?” in 2.24 s,
with 316 input and 74 completion tokens and a stop finish. The temporary
mandatory basis field mislabeled the greeting as general. It was removed.
The final deterministic boundary keeps short social replies conversational
and labels extended direct replies unverified. That correction was checked offline.

The live calls consumed 213.40 of the authorized 285.81 free neurons. Cloudflare
did not report separate reasoning counts. The complete local artifacts are in
`data/v2-cloudflare-replay-2dd61379/` and are ignored by Git. The live
evaluation established transport, partial-response persistence and pronoun
resolution. Factual accuracy, sourced synthesis, Groq's new routing contract
and the other representative conversations remain unverified live.

### Staged symbiote additions

The `--symbiotes` staging mode retrieved Flash Thompson (1389308166),
Knull (1389199450), Maximum Carnage (1387853142) and Venom: The Last
Dance (1390576961). The separate `data/venom-symbiotes-v1.json`
snapshot includes 47 prose sections and four matching Wikidata records.
The local heading/body lexical check ranked the expected Agent Venom, Knull
origin and original printing sections first. The expected film plot ranked
12th and needs better title-aware retrieval. Production remains on the
existing 36 chunks pending hosted relevance and continuity review.

## Before cutover

Confirm current free-provider headroom. Run representative live turns in V2,
review source-backed and unverified text against the corpus and reliable
references, then score the reserved holdout. Establish real request and token
consumption, check continuity switching and injection behavior end to end,
and qualify a separate index for the staged topic pack. Keep Cloudflare
selectable as a preview while qualification is pending.
