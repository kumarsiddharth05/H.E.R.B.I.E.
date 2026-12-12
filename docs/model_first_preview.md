# Model-first preview

The original engine remains the default. Snapshot `42fb134` is the V1 reference.
The V2 opt-in shares the existing API, read-only retrieval, free-target checks
and SQLite transcript store. Conversation metadata is additive. An older
transcript continues to render with the original claim and citation format.

## Execution and safety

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

## Before cutover

Confirm current free-provider headroom. Run representative live turns in V2,
review source-backed and unverified text against the corpus and reliable
references, then score the reserved holdout. Establish real request and token
consumption, check continuity switching and injection behavior end to end,
and qualify a separate index for the staged topic pack. Keep Cloudflare
selectable as a preview while qualification is pending.
