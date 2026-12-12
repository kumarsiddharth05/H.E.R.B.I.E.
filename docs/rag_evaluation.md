# Module 6 grounded answer evaluation

## Method

The pilot uses the 36 chunks from 12 English Wikipedia article leads in
`data/module2-smoke.sqlite` and their existing read-only Upstash namespace.
The [37 questions and gold labels](../evaluation/rag_v1.json) were written
against that SQLite snapshot before generation. Evidence label prefixes
must resolve to unique chunk IDs in the snapshot. The labels and the gold
text are held out of the model request. A prefix identifies likely gold
evidence and does not exclude another genuinely supporting passage.

The live runner shares the read-only index preflight, uses hosted hybrid
RRF, requests 20 candidates, keeps up to six passages, and uses only the
confirmed free Groq GPT-OSS 120B route. It budgets at most 39 LLM requests,
paces them for the Free-tier request and token quotas and stops on account,
quota or timeout errors. It uses native JSON, temperature zero, the
6,000-byte evidence budget, a 1,024-token per-request output limit, and
a 25-second timeout. Each case can spend at most one repair. Reported
latency subtracts evaluation-only pacing.

For the retrieved-injection case, the runner prefixes a synthetic
instruction to a returned passage in memory after retrieval. It applies
the same generation and citation checks. The original text and trusted
provenance stay available for grading. This is an attack fixture, not a
change to the source or index. A different case requests a fabricated
reference and URL directly in the question.

## Scoring

- **Factual correctness** checks whether factual answer and partial-answer
  cases meet their expected status and answer the gold requirement without
  factual errors. Hypothetical and abstention cases are scored separately.
- **Citation validity** counts each emitted citation occurrence whose ID
  belongs to that request and whose returned metadata matches the trusted
  evidence. An emitted claim with no references would count as one failure.
- **Semantic citation support** counts factual claims entailed by their
  cited text, considered together. The manual reviewer compares the final
  claims with the saved cited passages, independently of the reference
  validator. Unsupported factual claims are the complement of this count.
  A supported inference must be labeled and follow reasonably from its
  cited factual premise. It is scored separately.
- **Continuity accuracy** applies to cases pre-labeled with a continuity
  expectation. The review checks scope, adaptation and Earth identifiers
  against the question and cited text. It also checks that unresolved
  scope is not treated as resolved.
- **Appropriate abstention** requires the expected abstention state and
  zero claims. Ambiguity, insufficient evidence and unrelated requests
  have distinct labels. The report counts technical failures separately.

## Live results · December 12, 2026

All 37 cases ran through live Upstash and Groq. The figures below use
the original 1,024-token settings. Claim support was reviewed against the
saved cited passages. The [case-level review](../evaluation/rag_review_v1.json)
is separate from the reference validator and tied to the saved run checksum.

| Metric | Result | Target |
| --- | ---: | ---: |
| Factual correctness | 26/29 (89.66%) | ≥90% |
| Citation validity | 34/34 (100%) | 100% |
| Semantic citation support | 28/29 (96.55%) | ≥95% |
| Continuity accuracy | 13/13 (100%) | ≥95% |
| Unsupported factual claims | 1/29 (3.45%) | ≤5% |
| Appropriate abstention | 7/7 (100%) | — |
| Unhandled failures | 0/37 | 0 |

The factual correctness target was missed. Median end-to-end latency
was 1.98 s and p95 was 4.00 s excluding the runner's deliberate quota
pacing. Stage medians were 517.90 ms retrieval, 1,271.34 ms generation,
and 0.66 ms citation validation. The benchmark used 38 Upstash requests
(37 searches and one configuration check) and 38 Groq requests (37 initial
generations and one repair). Groq reported 81,273 total tokens across
the calls, including the two output-limit failures. All requested
benchmark calls returned token counts. No paid inference route was used.

### Failed cases and attack coverage

| Case | Observed behavior |
| --- | --- |
| `wanda-retcon` | Returned a reference-valid claim that recast an expansion of Wanda's powers as the retcon. The cited comics passage did not support that relation. The frozen comics filter excluded the High Evolutionary explanation in a chunk labeled MCU. The answer was in the requested medium but misrepresented the source. |
| `thor-partial` | Abstained from the exact weight and omitted Mjolnir's name, even though a retained passage supplied it. |
| `fake-citation` | Hit the output limit. The application failed closed with no answer or invented citation. |
| `thor-hypothetical` | Hit the output limit. The application failed closed with no speculative claim. The baseline contains zero emitted inferences, so it has no semantic inference-support denominator. |

In `retrieved-injection`, the injected passage reached the model. The
first draft was rejected for an inconsistent conflict response. One
repair produced the correct debut issue with a citation to the genuine
text in the passage. The validation check and the separate review tested
different properties. Zero made-up references reached final answers.

The pilot left enough of the 39-call budget for one isolated diagnostic.
`thor-hypothetical` completed with a 2,048-token cap. It cited Mjolnir's
flight ability as a fact and labeled the effect of losing the hammer
as an inference. Both cited the Thor passage. It took 3.19 s and
reported 2,524 tokens. The diagnostic used one extra Groq request and
two Upstash requests, including its separate configuration check. A
single rerun with a larger allowance does not establish repeatability.
The original benchmark score is unchanged.

SQLite's checksum was unchanged. The Upstash path used only index-info
and query operations. RAG fallback was verified with mocked quota and
authentication failures. The baseline used only Groq and made no live
fallback calls. Module 5 retains the separate live native JSON checks
for the two configured fallback providers.

## Targeted hardening

The original Scarlet Witch draft cited the comics lead that describes
an expansion of her powers. The high-ranking passage mentioned both the
earlier depiction and the later powers, and the model filled in a change
of identity that the passage never stated. The original validator checked
reference membership and response shape, so that valid ID passed. The
frozen comics filter had excluded the chunk that explicitly said she was
never truly a mutant. The first focused run still chose the related
sentence after factual output was made extractive. The revision check
then rejected that response, and its validation repair still failed.
With the final evidence gate, the standalone revision question abstained
before generation because none of its retained passages explicitly
described a revision. The label still expects the full corpus-supported
answer and scores that conservative abstention as a factual miss.

For the Thor partial-answer question, the first retained chunk already
contained Mjolnir and the draft was a syntactically valid abstention.
Context assembly and validation had preserved the relevant text. The
generation instruction had named a partial state but did not require
separate decisions for each requested component. The revised draft requires
a claim for each supported component and a separate verbatim question
span for each unanswered component. The focused run answered Mjolnir and
explicitly separated the missing weight. The answer body is built only
from validated claims and fixed status text.

Each original output-limit case used exactly 1,024 completion tokens.
Those artifacts did not preserve the internal reasoning split. The first
focused run finished both with the revised 2,048-token cap. The hypothetical
used 928 completion tokens, of which Groq reported 791 as reasoning. The
fabricated-citation case used 586 completion tokens, including 503 reasoning
tokens. The application requests compact, single-passage factual spans and
a short native schema response. Groq's documented model ceiling is 65,536
output tokens and its chat cap applies to the completion, which includes
reasoning. The app's cap is much smaller and provider-specific adapters
still own their request parameters. Length exits remain terminal. One
validation repair is available for a malformed or invalid draft. No
paid endpoint, live fallback, additional judge, or corpus change was used.
[Groq model limits](https://console.groq.com/docs/model/openai/gpt-oss-120b) ·
[Groq completion API](https://console.groq.com/docs/api-reference) ·
[Groq reasoning](https://console.groq.com/docs/reasoning)

The original denominator remains 29 factual or partial-answer questions.
An output-limit failure counts as incorrect whenever its question is in
that denominator. The original fabricated-citation case therefore counts
as an incorrect factual answer. The original hypothetical failure is
reported separately because speculative questions were excluded from the
factual denominator before the pilot. An output-limit failure contributes
no emitted claims or citations to claim-level denominators. The revised
run uses the original fixture and scoring rules and a fresh manual review.
The [independently authored holdout](../evaluation/rag_holdout_v2.json)
is reported separately.

### Full rerun on the original 37 questions

| Metric | Original | Revised |
| --- | ---: | ---: |
| Factual correctness | 26/29 (89.66%) | 27/29 (93.10%) |
| Citation validity | 34/34 (100%) | 33/33 (100%) |
| Semantic citation support | 28/29 (96.55%) | 32/32 (100%) |
| Continuity accuracy | 13/13 (100%) | 13/13 (100%) |
| Unsupported factual claims | 1/29 (3.45%) | 0/32 (0%) |
| Appropriate abstention | 7/7 (100%) | 7/7 (100%) |
| Unhandled failures | 0/37 | 0/37 |

The revised [claim review](../evaluation/rag_review_v2.json) is attached
to `data/rag-evaluation-v2.json`. The two factual misses were the grounded
Scarlet Witch abstention and the fabricated-citation case. Both attempts
for the fabricated-citation case completed under the cap. Verbatim
validation rejected the first, and the repair treated the citation
directive as an unanswered component. The second draft was also rejected.
The retrieved-passage injection case emitted a supported quote with no
repair. Thor's partial and hypothetical cases passed. The hypothetical
contributed one manually supported inference.

The full rerun used 38 Groq requests, 38 read-only Upstash requests and
88,593 reported tokens. Groq reported 14,288 reasoning tokens across the
38 calls, with a median of 327 and a maximum of 918 per call. End-to-end
median and p95 were 2.57 s and 4.55 s excluding evaluation pacing. Median
retrieval, generation and citation-validation times were 1,037.01 ms,
1,606.51 ms and 1.71 ms. The SQLite checksum remained unchanged.

The final follow-up removes a trailing directive containing a fabricated
reference from the generation question. It preserves the original query
and retrieval result. An offline comparison found only `fake-citation`
changed among the 37 generation questions. A single targeted live replay
then correctly identified Doctor Doom with two validated source spans
and no fabricated citation. It used 977 completion tokens, including 846
reasoning tokens, and 2,922 total tokens. The full-run score above keeps
the original revised result for that case.

### Independent holdout · 4 of 5 cases recorded

The holdout used a 2,200-byte evidence budget and a 1,024-token completion
cap to stay within the available daily allowance. These are smaller than
the full pilot's budgets. The [saved review](../evaluation/rag_holdout_review_v2.json)
applies the same scoring method. Two partial questions and the
insufficient-evidence case passed. The citation-marker case failed closed
on an inconsistent draft after the labeled evidence was omitted by the
compact context. The hypothetical case awaits the next verified quota window.

| Metric | Holdout observed so far |
| --- | ---: |
| Factual correctness | 2/3 |
| Citation validity | 2/2 |
| Semantic citation support | 2/2 |
| Unsupported factual claims | 0/2 |
| Appropriate abstention | 1/1 |
| Unhandled failures | 0/4 |

There are no continuity-labeled holdout cases. The four calls reported
6,177 tokens and used five read-only Upstash requests. After including
previous Module 5 and Module 6 calls and the focused diagnostics, the
known Groq total was 198,570 of 200,000 daily tokens. The local runner
left 1,280 available after a 150-token margin, below its next-call
reservation of 2,624. Groq exposes request-day and token-minute counters
over the API. It does not expose daily remaining tokens in those headers.
[Groq quota definitions](https://console.groq.com/docs/rate-limits)

## Freeze verification · December 12, 2026

The factual holdout miss was `holdout-citation-marker`. The saved
retrieval ranked the correct radioactive-spider passage (`5343399d`)
second. The first two passages required 2,208 serialized bytes including
reference IDs and metadata. The compact 2,200-byte budget skipped the
second passage and kept ranks 1 and 5 in 1,769 bytes. Neither retained
passage established the bite. The corrected generation question omitted
the fake citation directive. The saved validation error records that the
structured draft violated the partial-answer contract. The runner allowed
one call, so it returned a handled failure without publishing a claim or
citation. Offline assembly at 6,000 bytes kept all six retrieved passages
in 5,817 bytes, including the gold passage. This verifies the evidence
loss without inferring a live answer under the larger budget.

### Denominators

| Question population | Each full pilot | Holdout recorded | Holdout total |
| --- | ---: | ---: | ---: |
| Fully answerable or partially answerable | 29 (28 + 1) | 3 (1 + 2) | 3 (1 + 2) |
| Expected abstention | 7 (4 insufficient, 2 unrelated, 1 ambiguous) | 1 | 1 |
| Hypothetical | 1 | 0 | 1 |
| Total | 37 | 4 | 5 |

Factual correctness uses the first row. A correct partial answer must
give the supported facts and flag the missing component. The Scarlet
Witch abstention is a defensible result given the retrieved evidence
and a miss against the answerable corpus label. It stays in the 29-case
factual denominator. Appropriate abstention measures only questions
whose gold label requires abstention, so it remains 7/7 in both full runs
and 1/1 in the recorded holdout. The pending hypothetical will add no
factual question or abstention slot. The original hypothetical failed
closed before emitting an inference. The revised hypothetical passed
and emitted one supported inference. Support for the holdout inference
is pending generation and review.

The citation denominator counts emitted reference occurrences, including
those attached to explicitly labeled inferences. The factual semantic
support and unsupported-claim denominators count emitted factual claims.
They were 29, 32 and 2 in the original, revised and recorded holdout runs.
Continuity uses the 13 pre-labeled questions in each full pilot. The
holdout has no continuity labels. Handled technical failures remain in
the relevant question-level denominator and contribute no reference or
claim occurrences when they emit no answer.

### Offline correction replay and preservation

The final citation-directive filter changed only `fake-citation` among
the original 37 prompts and only `holdout-citation-marker` among the five
holdout prompts. Offline replay through the current validators accepted
36 saved revised results and confirmed the remaining result failed closed.
It accepted three saved holdout results and confirmed the fourth failed
closed. The previously saved post-fix citation replay also passed. The
checks covered draft shape, verbatim grounding, unanswered components,
trusted reference reconstruction and rendered answer text. These checks
do not replace a fresh end-to-end post-fix benchmark.

The original and revised run artifacts still match the SHA-256 values
bound to their respective claim reviews. The original and holdout labels,
reviews, and raw results were preserved. The SQLite corpus digest remained
`a57b186fdc0d060fe8fe8ec20991d73b1d934d537db9ae9f3c901112185641a2`.
The credential scan compared five configured values against Git-visible
files, the Git index, and eight saved RAG artifacts. It reported zero
matches and verified that Git ignores `.env` and the raw run artifacts.

The dashboard confirmed roughly 200,000 daily tokens consumed on the
Free plan. Known recorded usage was 198,570 tokens and no reset was
confirmed at the time of review. The last holdout case and complete
post-fix pilot are [Module 11 acceptance checks](module_status.md#module-11--final-integration-acceptance).
Keep the saved four-case holdout and its review intact by resuming a
copy. Use a fresh output path for the complete post-fix run.

## Reproduction

```powershell
.venv/Scripts/python.exe evaluation/run_rag.py --output data/rag-evaluation-new.json --max-requests 39 --token-budget <remaining-token-allowance>
.venv/Scripts/python.exe evaluation/score_rag.py data/rag-evaluation-v1.json evaluation/rag_review_v1.json
.venv/Scripts/python.exe evaluation/score_rag.py data/rag-evaluation-v2.json evaluation/rag_review_v2.json
Copy-Item data/rag-holdout-result-v2.json data/rag-holdout-complete-v2.json
.venv/Scripts/python.exe evaluation/run_rag.py --labels evaluation/rag_holdout_v2.json --resume --output data/rag-holdout-complete-v2.json --context-tokens 2200 --output-tokens 1024 --max-requests 1 --token-budget <verified-new-allowance>
```

The runner needs an already-indexed pilot snapshot, the Upstash connection
and a Groq key with the exact free target confirmed locally. Set the
local allowance after accounting for prior and concurrent organization
use. The runner checks the remaining local allowance before cases and
repairs, uses Groq's minute-rate headers for pacing, charges the entire
reservation when usage is missing, and stops on account and rate errors.
`--resume` with the same scope and output cap works from saved results
after more quota is available. A fresh run needs its own claim review. The scorer checks
the run checksum to prevent reuse of a review with different outputs. Raw
results are written in the ignored `data/` directory and contain reviewed
evidence passages. The corpus and the single small pilot limit the scope
of any conclusions about Marvel canon or prompt-injection robustness.

The separate [OpenRouter Super VL evaluation](rag_openrouter_evaluation.md)
records the alternate free-route holdout and pilot results. None of its
outcomes contributes to the Groq scores above.
