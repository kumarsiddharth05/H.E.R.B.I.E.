# Module 11 live verification

## Cloudflare hypothetical diagnosis

The original eight-case artifact kept the validation error and rejected
all output content for `thor-hypothetical`. The exact original draft
therefore cannot be recovered. An unchanged-prompt diagnostic used the
same evidence IDs, prompt digest and 2,048-token completion cap. It
reproduced the same validator failure and captured the locally
schema-valid draft before grounded validation.

The diagnostic draft set `status: "supported"` and
`unanswered: ["Speculation"]`. It made one factual claim quoting
Mjolnir's enhancement and flight ability, with one valid evidence
reference. It supplied no inference. The grounded checker requires
`unanswered: []` for supported and speculative statuses. A grounded
hypothetical also needs an inference tied to its factual premise.
The Cloudflare adapter parsed the provider's fields without rewriting
them. The immediate cause was model generation. The existing prompt had
both partial-answer and hypothetical instructions, which left room for
the model to treat the request to separate speculation as an unanswered
fact. The contract and validator were already explicit.

The correction adds one instruction only to detected hypothetical
prompts. A grounded premise and its conditional inference use
`speculative` and an empty unanswered list. The formatting instruction
itself cannot be an unanswered component. Validators and benchmark
labels were preserved.

The one-case post-correction replay returned `speculative`, an empty
unanswered list, a factual flight premise and a hedged inference using
the same citation. Grounded validation succeeded. The inference is
phrased as a likely loss of flight, so readers should keep its scope
within the cited comics premise. The unchanged diagnostic used 2,334
tokens and 98.554 neurons in 9.38 seconds. The corrected replay used
2,395 tokens and 99.913 neurons in 5.21 seconds. Both were within the
free allocation. The original eight-case result remains 7/8. The
targeted correction is separate and Cloudflare remains explicitly
selectable without automatic fallback.

| Local diagnostic artifact | SHA-256 |
| --- | --- |
| `data/gpt-oss-cloudflare-hypothetical-diagnostic-v1.json` | `0c48c124c5393e55b09cc2c5c6feb16347e599de3e83037dc1401841158d48b1` |
| `data/gpt-oss-cloudflare-hypothetical-post-fix-v1.json` | `6c6932f6b7f2c275445ec342ae2d3b2fe7c760d361c568d688fd073d50699bdf` |

## Groq holdout

The outstanding `holdout-cosmic-counterfactual` case was attempted
first with the previously recorded 2,200-byte context and 1,024-token
completion cap. Groq returned HTTP 400. The adapter recorded a sanitized
invalid-request error. The response supplied no token usage or further
diagnostic detail in that run. A focused retry at the production
2,048-token cap used 1,239 input and 755 completion tokens. It passed
provider JSON Schema validation and failed the grounded claim-text
check for invalid text or embedded citation metadata. It published no
answer or citation. No further holdout call was made.

The preserved copy of the four-case holdout with the failed first
attempt appended is `data/rag-holdout-complete-module11-v1.json`.
The independent focused retry is
`data/rag-holdout-hypothetical-module11-v2.json`. The original
four-case artifact and labels remain intact.

The [five-case holdout review](../evaluation/rag_holdout_module11_review_v1.json)
preserves the first four labels and scores. It records 2/3 factual
correctness, 1/1 appropriate abstention, 2/2 valid and semantically
supported factual references, and 0/1 successful hypothetical answers.
The saved citation-marker miss and the new hypothetical failure are
separate. The focused retry does not replace the failed holdout row.

### Offline holdout trace review

The request was reconstructed using the saved retrieval records,
evidence IDs, prompt, schema and completion cap. Both attempts retained
the Fantastic Four passage that explicitly connects their powers to
cosmic ray exposure. The 1,024-token attempt logged HTTP 400 before
schema validation and retained no provider error body. The 2,048-token
attempt logged valid JSON Schema, 755 completion tokens including 498
reasoning tokens, and the claim-text rejection. It did not exhaust its
completion cap. The trace discards rejected drafts, so the exact text
that caused the second rejection is unavailable.

A local control passed both validators using a verbatim cosmic-ray
premise and a conditional inference citing the same passage. Two
separate negative controls, a citation marker embedded in the claim
text and a claim longer than 500 characters, each reproduced the
saved rejection message. These controls identify possible reasons for
the second failure and do not establish which occurred. The evidence,
request schema and validators admit a correct answer. The saved traces
do not justify changing the validator, labels or provider handling.
This review sent no inference requests.

## Live conversations, agent and API

A loopback Uvicorn server used the existing Upstash index and the
confirmed free Groq key, with fallback disabled for the run. It used
a temporary SQLite conversation store. The production default remained
Groq. Liveness and readiness returned HTTP 200 and all seven scenarios
passed their checks.

| Scenario | Observed result | Groq calls |
| --- | --- | ---: |
| Comics question | Mjolnir with valid evidence and Marvel Comics scope | 1 |
| Pronoun follow-up | Resolved Thor and cited Odin in fresh retrieval | 1 |
| MCU continuity switch | Correct actor and debut, with MCU scope | 1 |
| Separate-session pronoun | Requested clarification without consulting the other session | 0 |
| Ambiguous Secret Wars | Requested clarification before retrieval | 0 |
| Compound MCU question | Decomposed two parts and returned both actors with citations | 1 |
| Unsupported serial number | Claim-free abstention after bounded generation | 2 |

The agent made one corpus search for each of the five answered or
abstained grounded turns. Their ten vector requests included namespace
preflight. The separate readiness check also used the hosted index.
The suite used six Groq requests and provider-reported usage totaled
14,245 tokens. It recovered saved citation details, retained separate
sessions, and verified deletion followed by HTTP 404. No quota,
timeout or provider errors were deliberately triggered. Offline
regression tests cover those failure paths.

The artifact `data/module11-live-integration-v1.json` records the
public responses, local traces and provider observations. Its SHA-256
is `a1d80343757cefc26db980d91bfa30821e12fcb9ca344af1d061f2d125bc2fea`.

## Post-fix Groq pilot

The replay started after the holdout and integration checks, using the
original 37 labels, live Upstash retrieval, the 6,000-byte evidence
budget, and a 2,048-token completion cap on the confirmed Free plan.
It stopped on the first HTTP 429 at case 21, `two-actor-names`.
Groq identified this as a token-rate error. The saved response did
not identify the minute or daily limit window. No further generation
was sent after the stop.

The partial run used 23 Groq requests and 22 vector requests. Groq
reported 51,244 tokens on successful responses. The local budget
accounted for 55,992 tokens including the full reservation on the
429 because no usage was reported for that request. Median measured
case latency was 2.52 seconds excluding quota pacing.

The [partial claim review](../evaluation/rag_module11_partial_review_v1.json)
applies the frozen rubric to the 21 attempted cases. There were **18/21**
correct factual answers, **20/20** valid citations and semantic claim
support, **3/4** continuity outcomes, and **0/20** unsupported factual
claims. The unexecuted abstention and speculative cases contribute no
denominator. The rate-limited case counts as incorrect and fails its
continuity check under the existing rubric. The two other misses were
the Fantastic Four origin question, rejected twice by verbatim-span
validation, and the Spider-Man actor comparison, which named both
actors correctly but left the comparison unanswered.

The local artifact `data/rag-evaluation-module11-post-fix-v1.json`
contains the 21 attempted cases, including the 429. Its checksum is
recorded in the review. Completion requires confirmed daily headroom
and the remaining sixteen cases. Preserve this attempt if continuing
from a copy. The operator confirmed that the daily token balance and
the exhausted window remain unknown. No connectivity test or retry was
sent to probe the limit. Across the two holdout attempts, seven
integration scenarios and partial pilot, 31 Groq requests reported
67,483 tokens wherever usage was supplied. Local budgeting accounted
for 74,855 tokens, including reservations for the two requests without
usage. Account-wide usage from other clients remains unknown.

The qualification and verification work is recorded for review. The
full pilot and successful Groq hypothetical holdout remain open
acceptance checks, so Module 11 is not marked fully accepted.

Offline regression passed 220 tests with two opt-in live retrieval
skips. Ruff lint, formatting and the Git whitespace check passed.
