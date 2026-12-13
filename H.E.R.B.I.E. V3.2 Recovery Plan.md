# H.E.R.B.I.E. V3.2 Recovery Plan

Prepared by Claude, 12 December 2026, for ChatGPT (architect) and Codex (implementer). Baseline: checkpoint d55882f (256 backend tests, 12 browser checks).

Basis: the owner's V3.2 capability-gap report and the source reviewed earlier (agent.py, agent\_planning.py, rag.py). Not yet seen: retrieval.py, agent\_tools.py, query\_resolution.py, llm.py, the image-discovery code, the presentation engine and the frontend. Items are marked \[Confirmed\] (stated by the owner from real usage, or verified externally on 12 December 2026) or \[Suspected\] (needs a file or a trace).

## 1. Verdict

The gap is not one defect. Six separate problems are stacked, and the green test suite hides them because it checks components with scripted inputs.

1. &#91;Confirmed\] Marvel's official developer API is retired (the portal redirects to marvel.com and no keys are issued), and Wikimedia has little fictional artwork. There is currently no working image strategy.
2. &#91;Confirmed\] Retrieval returns nearest neighbors even when nothing relevant exists (the Deadpool question returned Ultimate Carnage and Ultimate Venom). \[Suspected causes\] hybrid fusion scores are rank-based so they cannot express 'irrelevant'; the entity registry only knows entities that are in the corpus; the corpus has no Deadpool content.
3. &#91;Confirmed\] Internal machinery leaks into prose ('The supplied excerpts discuss...', a literal \[general\] marker). \[Suspected causes\] labels share a channel with prose, and the prompt still frames the model as an excerpt analyst.
4. &#91;Confirmed\] Features that pass tests do not appear in real use (even the successful Hemsworth image discovery was not visible). \[Suspected cause\] tests use mocked model and provider outputs, so discovery, payload, presentation engine and UI have never been exercised together for real.
5. &#91;Confirmed\] Presentation is the same Markdown flow with different typography. \[Suspected cause\] there is no block-level view model, and layout is not driven by structured data that exists independently of the LLM.
6. &#91;Confirmed\] Factual slips (Toxin described as Venom's offspring) and summary-like answers. The cause is mostly model knowledge plus thin evidence, so the cure is curated facts, better evidence and a better prompt, not more validation.

The architectural constraints stay: one generative call per substantive turn, none when idle, no automatic retries or fallback, no paid inference, Python for retrieval and orchestration, React for presentation. Everything below fits inside them. No multi-agent design is needed.

## 2. What the constraints imply

- Because there is no separate decision call, every decision that is not language understanding must be deterministic Python: entity resolution, retrieval gating, image lookup, quick answers, layout choice.
- Because there are no retries, the model output parser must be lenient and degrade to a safe default instead of failing.
- Structured Marvel data (entity cards) becomes the engine for images, comparisons and quick answers, since the model cannot be asked a second time.
- Streaming the single response is not extra inference, and it is the biggest lever for Gemini-like fluidity. Evaluate it in Phase 4.

## 3. Workstream A - Reality harness (first, 1 to 2 days)

This is the root cause of 'passing tests, failing product'.

1. Add a per-turn debug trace, stored with each message and shown in a developer-only overlay: resolved entities; retrieval candidates with every score channel; admitted and discarded passages with reasons; prompt variant; raw model output; parser result; image candidates per provider with outcome; chosen presentation blocks; timings and token use.
2. Record real sessions: a script sends the 40-prompt live set (section 12) to the real provider once and stores the raw model outputs as fixtures. API-level and browser tests replay these recorded real outputs, never hand-written mocks.
3. Trace the observed failures and attach evidence before fixing anything: (i) Deadpool: candidates, scores, entity ids and why each was admitted; (ii) Hemsworth: discovery result, response payload field, rendered DOM and the image network status; (iii) where the \[general\] marker originates (schema, prompt or renderer); (iv) the Toxin claim: evidence supplied versus model output; (v) why Galactus, Venom, Carnage and Toxin showed no image.
4. Browser checks on recorded real outputs with screenshots: image element present and loaded (naturalWidth above zero), expected block types present.

Acceptance: a written root-cause table for the failures above with evidence, the trace overlay working, and cassettes recorded.

## 4. Workstream B - Evidence admission (1 to 2 days)

Problem: top-k search always returns something, and the model is forced to deal with it.

1. Resolve subject entities first (Workstream C registry).
2. If subjects resolved, search with a metadata filter on those entities plus linked entities. Only if results are too few, run an unfiltered search whose results face the stricter gate below. If no subject resolved, run unfiltered.
3. Admission gate for each candidate: admit if its entity matches a subject or linked entity, or if a subject alias appears in the text AND the dense-similarity channel clears a calibrated threshold. Otherwise discard and log the reason. Reciprocal rank fusion scores are rank-only, so confirm in retrieval.py which per-channel scores Upstash returns and gate on those, or on entity metadata.
4. Cap admitted evidence at 4 to 5 passages and about 3,000 tokens (check that the earlier byte-versus-token budget bug is fixed).
5. If zero passages are admitted, use a no-sources prompt variant: the model answers from its own knowledge like a confident expert, with no source chips and no mention of retrieval.
6. Calibrate on 60 labeled queries (30 answerable from the corpus, 30 not). Targets: false admission at most 5 percent, in-corpus recall at least 85 percent, measured offline with no model calls.

Acceptance: Deadpool-style queries admit zero unrelated passages; calibration report committed.

## 5. Workstream C - Entity registry and fact cards (3 to 4 days)

This fixes relevance, powers images, comparisons and quick answers, and needs no inference.

1. Build an offline registry of roughly 3,000 to 5,000 Marvel entities from Wikidata and Wikipedia: id, canonical name, aliases, type (character, team, place, artifact, event, creator, actor, film, series), continuity (comics, mcu, other\_adaptation), Wikipedia title, and structured fields where available (creators, first appearance, affiliations, origin or species, portrayed\_by, related entities). A script rebuilds it; commit the script and the generated file. Follow Wikimedia API etiquette (descriptive User-Agent, rate limits) and record licenses.
2. The resolver uses this registry, so Deadpool resolves even before any Deadpool article is in the corpus.
3. A fact card is a deterministic per-entity record used by the UI (fact strip, comparison) and by quick answers.
4. Quick answers with zero generative inference for narrow patterns ('who created X', 'who plays X', 'first appearance of X'): answer from the card with a short templated sentence plus card UI, only when the field exists and the entity resolved with high confidence. Otherwise use the model.
5. Comparisons of two or more resolved entities render a table from card fields; the model's prose adds interpretation.

Acceptance: Deadpool, Galactus, Carnage, Toxin, Doom, Magneto and Hemsworth all resolve; 'who created Deadpool' answers correctly with no model call; Doom versus Magneto renders a data-driven table.

## 6. Workstream D - Conversation contract and prompt (2 to 3 days)

Problem: the model still behaves as an excerpt analyst and its bookkeeping leaks into prose.

1. Output format for the single call: natural prose first, then a delimiter line and a compact JSON footer containing intent (greeting | smalltalk | fact | overview | exploration | comparison | storyline | hypothetical | analysis | off\_topic), entities mentioned, per-paragraph basis (sourced | general | speculation | conversation) with evidence ids for sourced paragraphs, and 0 to 3 follow-ups. Labels never appear inside prose.
2. Lenient parsing (no retries): if the footer is missing or invalid, show the prose, mark paragraphs general, drop follow-ups, and infer intent in Python. A parse problem must never surface as an error.
3. Meta-talk safety net (deterministic): drop display sentences containing phrases such as excerpt, supplied, passage, corpus, retrieved, provided sources, \[general\], \[sourced\], 'as an AI'; log each removal. The prompt is the primary fix; this is the net.
4. The UI shows provenance as small source chips and a subtle general-knowledge tag, never as sentences. Uncertainty appears in prose only when it changes the answer, inside the sentence it affects.
5. Core prompt rules: You are H.E.R.B.I.E., a deeply knowledgeable, curious Marvel companion who talks like a well-read friend. Use any provided notes silently when they help and ignore them when they do not; never mention notes, excerpts, sources or retrieval, and never apologise for what was not provided. Always make clear whether you mean the comics, the MCU or another adaptation. A direct fact gets a direct answer in one to three sentences. Exploration gets an engaging narrative with a point of view. Analysis and philosophy get real argument, tensions and counterpoints. Comparisons weigh both sides. Present interpretation as interpretation. End exploratory answers with two or three inviting directions.
6. Python sets the output budget by intent before the call (for example fact about 120 tokens, overview about 450, analysis about 700); no extra calls.

Acceptance: on the live set, zero meta-talk or bracket markers; greetings handled warmly; 'who created Deadpool' answered naturally.

## 7. Workstream E - Visual pipeline (4 to 6 days)

### 7.1 Source reality (verified 12 December 2026; re-verify before building)

- Marvel developer API: retired. Do not plan on it.
- Wikimedia Commons and Wikidata: free-licensed images for real people (actors, creators) and real places; fictional character art is mostly non-free and must not be reused outside Wikipedia.
- TMDB: free key; posters, backdrops and cast photos for MCU films and series. Non-commercial, needs the TMDB logo and a not-endorsed notice, caching limited (community report says six months). Read the current terms.
- Comic Vine API: free key with an account; character images and covers. Non-commercial only, must link back to Comic Vine on pages that use its data, about 200 requests per resource per hour, no cross-origin browser calls (use the Python backend), no reproducing the data elsewhere. Read the current terms.
- Fan wikis and Marvel.com images: do not use.

### 7.2 Tiered asset resolver (Python, no inference)

- Order: real people and places via Commons or Wikidata; MCU characters, films and series via TMDB; comics characters, covers and storylines via Comic Vine; then a designed plate.
- Resolve offline, not per turn: a build script maps each registry entity to provider ids and writes assets.json (provider, url, width, height, attribution, license, fetched\_at, expires\_at). Runtime only reads this table, so images appear instantly and cost no quota. Refresh according to each provider's terms.
- Attribution is a first-class field rendered in the UI (credit line, provider logo where required).
- Decide per terms between direct hotlinking and a proxy cache; handle failures with the fallback plate.
- Relevance rule: attach an image only when the entity is the subject of the answer; one hero image and up to three supporting images.

### 7.3 Designed fallback plates (always available)

For any entity without a licensed image, render a deterministic character plate in React or SVG: name lockup in the display face, a signature palette from a small curated table for the top 150 characters (hashed palette for the rest), a halftone dot field, a comic-panel frame and a simple monogram glyph (not a trademarked logo). It must look intentional, not like a missing image, and it protects the product if providers change terms.

### 7.4 Honest expectation

Comic artwork coverage will be partial and limited to non-commercial use. The product must feel complete without art. If the owner ever plans a public or commercial release, image licensing has to be revisited first.

Acceptance: Galactus, Venom, Carnage, Toxin and Hemsworth each show a licensed image with credit or a designed plate in a real browser session; no broken image icons.

## 8. Workstream F - Adaptive presentation engine (4 to 6 days)

A Python composer turns (intent, resolved entities, fact cards, assets, admitted evidence, model prose and footer) into a typed block list. React renders blocks. No inference.

First block set: Hero (name, tagline from card, image or plate); QuickAnswer; Prose (paragraphs with inline source chips); FactStrip (created by, first appearance, aliases, affiliations, portrayed by); Comparison (two or three entities side by side); Storyline (arc, years, key issues, cover if available); Timeline (only when evidence supports an order); Related (entity chips); FollowUps (rabbit-hole chips); Sources (collapsed).

Selection rules (deterministic, from the footer intent with a Python fallback):

- fact or quick answer: QuickAnswer plus small FactStrip, no hero.
- overview or exploration of one entity: Hero, Prose, FactStrip, Related, FollowUps.
- comparison: Comparison first, then Prose, with small images side by side.
- storyline: Storyline, Timeline if available, Prose.
- hypothetical or analysis: Prose with a premise strip, no decorative imagery.
- greeting, smalltalk, off-topic: plain message with suggestion chips.

Feel: render Hero, FactStrip and Comparison before the first token arrives; stream prose into a stable layout with no jump; support reduced motion and keyboard focus order.

Turning the references into rules, not decoration: Gemini fluidity means streaming, instant hero, no layout shift. Apple editorial means a 62 to 72 character reading measure, a strong type scale and a restrained palette. Criterion means image-forward, full-bleed hero crops and a dark mode. Linear craft means one spacing scale, hairline borders, precise micro-interactions and keyboard shortcuts. Marvel identity means condensed display type, halftone texture, red used sparingly and comic-panel framing for storylines.

Acceptance: a screenshot set of eight canonical turns (fact, overview, comparison, storyline, hypothetical, greeting, off-topic, no-image entity) that the owner judges clearly different from a plain chat layout.

## 9. Workstream G - Corpus expansion (parallel, 4 to 8 days)

- Order by what the owner actually asks: first the tested entities (Deadpool, Galactus, the Venom family, Doom, Magneto, Thanos, Spider-Man, Iron Man, Thor, Hulk, core X-Men and Avengers), then the top 200 characters, 30 events and arcs, about 60 MCU films and series, 40 creators, key teams, places and artifacts.
- Full Wikipedia articles by section (CC BY-SA, attribute) and Wikidata ids. Fandom wikis only after each wiki's license and terms are recorded.
- Use the registry to pick articles and to stamp every chunk with entity\_id, continuity and section type.
- Add short hand-written fact-sheet chunks for relationships models often get wrong: symbiote lineage (Venom, Carnage, Toxin and others), Spider-Man variants, Doom's titles, Thor and Odinson naming. Rank them highly. This is the direct fix for the Toxin error class.
- Stage ingestion and respect the Upstash free-plan daily update cap (10K per day on the plan checked earlier; re-verify). Evaluate retrieval on the labeled set before switching indexes.

Acceptance: each tested entity has at least five relevant chunks and passes the admission calibration.

## 10. Workstream H - Depth and reliability (ongoing)

1. Score depth on the live set with its own rubric (insight, narrative engagement, structure, accuracy, not a summary). Compare candidate models on the same set only if depth is still weak after the prompt and evidence fixes.
2. Keep a regression list of known errors (the Toxin lineage first) as live-set prompts with expected facts.
3. Add an offline script that extracts relationship claims from recorded outputs for human spot checks.
4. Be honest: the model will still err on deep lore sometimes. The goal is fewer errors, with evidence and fact sheets covering the most-asked entities.

## 11. Sequencing and gates

- Phase 1 (days 1 to 2): A.
- Phase 2 (days 3 to 5): B and D, with the registry build from C started in parallel.
- Phase 3 (days 6 to 9): rest of C (cards, quick answers), E (resolver and plates).
- Phase 4 (days 10 to 14): F (blocks), streaming evaluation, UI polish.
- G runs from Phase 2 onward; H closes every phase.

Gate for every phase: the live 40-prompt run, the screenshot set, and the owner's own ten-minute unscripted conversation. No phase is closed on test counts.

## 12. Live evaluation set (40 prompts)

Include the owner's real tests: Galactus, Venom, Carnage, Toxin, Chris Hemsworth, 'who created Deadpool', Doom versus Magneto, 'compare Carnage and Toxin'. Add greetings (3), vague exploration (5), pronoun follow-ups (5), comics versus MCU (4), a storyline (3), character or philosophical analysis (4), hypotheticals (3), off-topic (2), entities not in the corpus (4). Hold out 10 prompts and never tune on them.

Automatic checks per response: no reject-phrases or bracket markers; admitted evidence relevant (entity match); image or plate present when the subject is eligible; length within the intent budget; footer parsed. Human rubric: naturalness, depth, accuracy, visual distinctness.

## 13. Rules for ChatGPT and Codex

1. No phase is done on test counts. Each report includes the debug-trace evidence, real transcripts, screenshots and what remains unverified.
2. No hand-written mocks of model output in API or browser tests; use recorded real outputs.
3. Do not add extra generative calls for images, layout or retries, and do not enable fallback.
4. Do not add regex rules to patch single failing prompts; fix through data, prompt, gate design or presentation rules, and show the trace.
5. Respect every provider's terms; record the license and attribution requirements in docs before using any source.
6. Keep changes behind a flag until a phase gate passes; small commits.
7. ChatGPT: challenge this plan before assigning work and record disagreements with reasons.

## 14. Needed next

Files: retrieval.py, agent\_tools.py, query\_resolution.py, llm.py, the image-discovery module, the presentation engine and the frontend chat components, plus the raw model output and API payload for three real turns (Deadpool, Hemsworth, Carnage versus Toxin).

Owner decisions: whether the project stays non-commercial (it decides which image sources are allowed), whether streaming is acceptable, which TMDB and Comic Vine accounts to register, and the product voice.
