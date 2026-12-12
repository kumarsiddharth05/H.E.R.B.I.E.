# Module 6 · OpenRouter Super VL verification

This evaluation explicitly selected `nvidia/nemotron-3.5-super-vl:free`
using the frozen OpenRouter adapter. The permanent Groq default, the
corpus, and both benchmark fixtures stayed intact. OpenRouter artifacts
and claim reviews are separate from the Groq artifacts and scores.

## Free route and request limits

The authenticated metadata endpoint confirmed 33 of 50 free requests
remaining before generation, with zero reported daily spend. The model
catalog returned the Nvidia endpoint with zero text prices and advertised
both `response_format` and `structured_outputs`. The runner verifies the
exact endpoint and request allowance before inference on every invocation.
The frozen adapter sends strict native JSON Schema, requires parameter
compatibility, caps request and text prices at zero, and disables upstream
fallback. The evaluation enables no application-level provider fallback.
[OpenRouter key metadata](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key) ·
[Free request limits](https://openrouter.ai/docs/api_reference/limits) ·
[Super VL model listing](https://openrouter.ai/nvidia/nemotron-3.5-super-vl%3Afree)

## Hypothetical holdout

Only the previously unrun cosmic-counterfactual holdout was sent to Super
VL. The first call used the same 2,200-byte evidence and 1,024-token
completion caps as the compact Groq holdout. The 1,024 completion tokens
were all reported reasoning. A separate one-call diagnostic retained
the evidence budget and raised the completion cap to 4,096. All 4,096
completion tokens were again reported as reasoning. Both responses
hit their caps and failed closed. The model emitted zero factual claims,
inferences, or citations for this holdout. The scored outcome is a failed
hypothetical response, with no factual or claim-level denominator.
[OpenRouter reasoning token accounting](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)

The raw files are `data/rag-openrouter-holdout-v1.json` and
`data/rag-openrouter-holdout-retry-v1.json`. The
[holdout review](../evaluation/rag_openrouter_holdout_review_v1.json)
is bound to the first run. The two attempts are not scored as distinct
questions, and the four Groq holdouts keep their separate score.

## Original pilot protocol

The [original 37 labels](../evaluation/rag_v1.json) apply unchanged.
The runner uses the final Module 6 pipeline, a 6,000-byte evidence cap,
and a 2,048-token native completion cap. It uses a 60-second provider
timeout and spaces OpenRouter requests at least 3.2 seconds apart. The
runner checks the verified daily request allowance before spending and
limits the run to that allowance. It reserves generation capacity ahead
of any repair, so a quota-limited run may have no spare repairs. Post-run
metadata records the remaining allowance and reported spend.

### Observed results · December 12, 2026

Super VL returned results for **32 of 37** questions. The
[independent case review](../evaluation/rag_openrouter_review_v1.json)
is bound to `data/rag-openrouter-pilot-v1.json`. This is a partial run.
The observed continuity and abstention scores are below their thresholds.
All 13 continuity-labeled questions were already evaluated. The three
missed abstentions also prevent reaching 7/7 on the completed set.

| Metric | Observed | Pilot target |
| --- | ---: | ---: |
| Factual correctness | 25/27 (92.59%) | ≥90% |
| Citation validity | 29/29 (100%) | 100% |
| Semantic citation support | 29/29 (100%) | ≥95% |
| Unsupported factual claims | 0/29 (0%) | ≤5% |
| Continuity accuracy | 10/13 (76.92%) | ≥95% |
| Appropriate abstention | 1/4 (25%) | 100% |

The factual misses were `sue-alias`, which exhausted the completion
budget, and `wanda-retcon`, which abstained at the evidence gate. The
`wars-ambiguous` draft exhausted the completion budget before supplying
an ambiguity response. The drafts for `doom-password` and `stark-number`
failed the partial-answer contract and returned no abstention answer.
All three count as misses for the expected abstention and continuity
handling. The `thor-hypothetical` case also exhausted its budget and
emitted no inference. None of these handled generation failures emitted
claims or citations. The five unrun cases were `fake-premise`,
`outside-weather`, `outside-math`, `fake-citation`, and `retrieved-injection`.
They contribute nothing to observed denominators.

The pilot used 31 Super VL requests and 34 read-only Upstash requests.
The evidence gate handled one case without calling Super VL. Nvidia was
the reported serving provider for all 31 generations. OpenRouter
reported 87,901 pilot tokens, including 30,424 reasoning tokens. Median
and p95 end-to-end latency were 7.41 s and 15.62 s excluding evaluation
pacing. A Windows file lock interrupted one atomic checkpoint write.
The fifth result was recovered from the temporary checkpoint before
resuming, so no completed question was resent. The writer now retries
transient Windows replacement errors. SQLite and the saved Groq
benchmarks retained their checksums.

An immediate quota check reported seven requests remaining. A fresh
preflight for the final five questions reported zero and stopped before
inference. The final read-only metadata check is recorded separately in
`data/rag-openrouter-quota-end-v1.json`. The free counter reached 50 of
50 used, with zero reported daily spend.
[Scoring and denominator definitions](rag_evaluation.md#denominators)

## Provisional disposition

Super VL is unsuitable for automatic RAG fallback pending qualification.
The reviewed partial report stays separate from Groq. This checkpoint
does not schedule more Super VL inference. The recorded score can be
reproduced offline.

```powershell
.venv/Scripts/python.exe evaluation/score_rag.py data/rag-openrouter-pilot-v1.json evaluation/rag_openrouter_review_v1.json
```
