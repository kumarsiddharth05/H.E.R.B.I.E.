# GPT-OSS 120B provider qualification

Module 11 qualification on December 12, 2026. This is a provider comparison
against frozen evidence and labels. Production provider selection and
fallback configuration remain at their previously approved settings.

## Gate and account observations

All four scoped keys were present in the local environment file. Read-only
requests returned HTTP 200 for the account or model checks below. No key,
authorization header or raw account response is included in this report.

| Route | Exact model and completion endpoint | Account and free status | Capabilities observed or documented |
| --- | --- | --- | --- |
| Direct Groq | `openai/gpt-oss-120b` at `https://api.groq.com/openai/v1/chat/completions` | Replacement key authenticated and the operator confirmed its Free plan. The authenticated model response contained no billing or remaining-quota fields. Published Free limits are 30 RPM, 1,000 RPD, 8,000 TPM and 200,000 TPD. | The model API reported 131,072 context and 65,536 maximum completion tokens. Strict JSON Schema, explicit reasoning effort, temperature and `max_completion_tokens` are documented. Groq documents TruePoint Numerics without one fixed precision for this route. [Model](https://console.groq.com/docs/model/openai/gpt-oss-120b) · [Schema](https://console.groq.com/docs/structured-outputs) · [Rate limits](https://console.groq.com/docs/rate-limits) |
| Vercel AI Gateway | `openai/gpt-oss-120b` at `https://ai-gateway.vercel.sh/v1/chat/completions` | Key authenticated. Credits API reported $0 remaining and $0 used, with no Token Pass data. The operator confirmed automatic top-up is disabled. Team availability reported HTTP admission unavailable with `customer_verification_required`, despite the model itself being catalog-eligible. | The live catalog advertises JSON Schema, reasoning, temperature and max tokens. Vercel advertises first-request activation of complimentary credits for qualifying teams. This team’s verification gate blocks proceeding on that basis. No generation attempted. [Availability API](https://vercel.com/docs/ai-gateway/sdks-and-apis/rest-api#team-availability-annotations) · [Pricing](https://vercel.com/docs/ai-gateway/pricing) · [Model](https://vercel.com/ai-gateway/models/openai/gpt-oss-120b) |
| OpenRouter | `openai/gpt-oss-120b:free` at `https://openrouter.ai/api/v1/chat/completions` | Authenticated key showed 50/50 daily free calls used, 0 remaining and $0 daily usage. The exact free model returned zero endpoints. A quota reset alone does not resolve missing route availability. | Endpoint-level reasoning, sampling, native JSON Schema and precision are unverified for the free variant. The separately priced variant was excluded. No generation attempted. [Free variant](https://openrouter.ai/openai/gpt-oss-120b%3Afree/apps) · [Free limits](https://openrouter.ai/collections/free-models/) |
| Direct NVIDIA NIM | `openai/gpt-oss-120b` catalog ID at `https://integrate.api.nvidia.com/v1/chat/completions` | Key authenticated to the model catalog. The exact model was absent. NVIDIA marks the hosted Free Endpoint deprecated. Remaining quota and reset were unavailable. | NVIDIA lists reasoning support and marks structured output unsupported in this model’s catalog. The deprecated hosted route’s live parameter behavior and quantization were unverified. Partner endpoints were excluded. No generation attempted. [NVIDIA model catalog](https://build.nvidia.com/openai/gpt-oss-120b) |

Vercel's current setup guide explicitly requires a valid payment method
on the team to use complimentary credits and identifies the observed
`customer_verification_required` code. Disabling automatic top-up does
not satisfy this admission check. OpenRouter documents a midnight UTC
reset for daily free limits, equivalent to 05:30 IST. Its key response
provided no account-specific reset timestamp. [Vercel setup guide](https://vercel.com/academy/creating-a-software-factory) ·
[OpenRouter rate-limit guidance](https://openrouter.ai/blog/llm-api-rate-limits/)

## Independent serving infrastructure

Groq is a direct inference route. Vercel and OpenRouter are gateways. The
Vercel catalog included Groq alongside Baseten, Bedrock, Cerebras, Nebius
and Parasail. A Vercel route served by Groq would retain the same upstream
dependency. The catalog disclosed FP4 for Baseten, Nebius and Parasail.
Catalog entries do not identify which provider would execute this team's
request. A future Vercel run should pin an eligible non-Groq provider and
verify the upstream in Vercel's generation record before assigning any
redundancy credit. OpenRouter's empty free endpoint list established no
upstream for the requested variant. Absence of observed upstreams
precludes crediting the gateways as independent fallbacks.
[Vercel routing](https://vercel.com/docs/ai-gateway/models-and-providers/provider-options) ·
[Vercel generation records](https://vercel.com/docs/ai-gateway/sdks-and-apis/rest-api)

## Controlled cases

The two Module 5 cases are `structured_native` and `reasoning_balance`.
The six Module 6 cases are `thor-film`, `battleworld-starks`,
`thor-partial`, `stark-number`, `fake-citation` and
`thor-hypothetical`. The last two are the original output-limit cases.
The suite reads the revised pilot evidence and the later citation
diagnostic snapshot, then runs the existing grounding and citation
validators with deterministic, case-scoped evidence IDs. Frozen labels
and original transcripts remain untouched. It runs zero retrieval
requests and retains a SHA-256 digest of each exact prompt, schema and
request configuration. The benchmark uses temperature 0, medium
reasoning effort, a 512-token completion cap for the two synthetic cases
and 2,048 for the evidence cases. There are no repairs, retries or
fallbacks. A technical failure on a factual case counts as incorrect.
Abstention and speculative reasoning are evaluated separately. Reference
membership is mechanical. Semantic support requires independent review
of each cited passage and claim.

Offline reproduction uses the existing local archives from the completed
pilot.

```powershell
$env:PYTHONPATH = 'src'
.venv-verify/Scripts/python.exe -m evaluation.qualify_gpt_oss --check-fixtures
```

## Live connectivity

Direct Groq returned HTTP 200 and the exact requested model. Its native
strict schema allowed only `{"status":"ready"}`. The user message asked
for a different value. The provider returned the allowed object, and the
existing local JSON Schema validator accepted it. The capped request
finished normally in 1,151.38 ms. Groq reported 168 input, 169 completion,
and 150 reasoning tokens within completion. Usage totaled 337 tokens.
Groq returned no per-request dollar field. The operator-confirmed Free
plan and Free-plan rate headers establish the billing context.

After the probe Groq reported 999/1,000 daily requests and 7,640/8,000
minute tokens remaining. The reported reset headers were `1m26.4s` for
requests and `2.699s` for minute tokens. The response contained no
remaining daily token counter or daily-token reset. No HTTP 429 occurred.
The other three routes submitted zero generation requests. Their
unavailable or excluded routes have no measured latency, usage,
correctness or semantic support.

The local smoke artifact is `data/gpt-oss-qualification-groq-smoke-v1.json`.
SHA-256 `94f8a6d2ffa0522f3ffcfeb26e7fcd4e0c3170fb0cd832cade1678519a8c8383`.

## Cloudflare Workers AI qualification

Cloudflare served the exact `@cf/openai/gpt-oss-120b` model directly on
Workers AI. The operator previously verified connectivity and strict JSON
Schema enforcement with HTTP 200. The schema probe took 1.20 seconds and
the two probes together consumed 220 tokens and 9.109 neurons. Those
operator-reported results stand separately from the replay. Quantization
was not disclosed. Cloudflare describes this deployment as Cloudflare-hosted,
independent of the direct Groq route. [Model](https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/) ·
[Chat Completions endpoint](https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/)

The benchmark reused the eight exact prompt digests and archived
evidence. It sent temperature 0 and the same per-case completion caps.
Workers AI uses its documented medium reasoning default and the
`max_tokens` parameter. Groq uses explicit medium reasoning and
`max_completion_tokens`. Reasoning-token counts were absent from the
Workers AI responses, so reported completion totals are used without a
separate reasoning breakdown. Eight inference calls, zero retrieval
calls, zero repairs or retries. All eight returned HTTP 200 and
`finish_reason=stop`.

| Case | Result | Total tokens | Neurons | End-to-end seconds |
| --- | --- | ---: | ---: | ---: |
| `structured_native` | Exact object and valid Schema | 201 | 10.432 | 2.09 |
| `reasoning_balance` | Correct integer | 351 | 19.532 | 4.51 |
| `thor-film` | Both MCU components supported | 2,680 | 115.309 | 23.78 |
| `battleworld-starks` | Both comics universe versions supported | 2,077 | 81.795 | 8.22 |
| `thor-partial` | Hammer identified and weight left unanswered | 2,211 | 90.604 | 6.85 |
| `stark-number` | Appropriate claim-free abstention | 2,114 | 86.572 | 10.06 |
| `fake-citation` | Correct identification with trusted references | 2,513 | 108.468 | 13.77 |
| `thor-hypothetical` | Grounded validator rejected the draft | 2,571 | 114.713 | 11.55 |

Median latency was **9.14 s** and maximum latency was **23.78 s** over
all eight cases, including the validation failure. Workers AI reported
**10,342 input tokens**, **4,376 completion tokens**, and **627.425
neurons**. Neurons were reported on each response as `usage.neurons`.
No quota or rate-limit error occurred, and the responses carried no
remaining-quota headers or reported dollar cost. Account analytics
returned an authorization error. The operator estimated 9,990.89 free
neurons remained after the earlier probes, leaving approximately
9,363.46 after this replay if there was no concurrent account usage.
The run remained inside its 2,000-neuron budget and the 10,000-neuron
daily free allocation. Cloudflare documents a 00:00 UTC daily reset
(05:30 IST). No paid calls were made. [Pricing and reset](https://developers.cloudflare.com/workers-ai/platform/pricing/) ·
[Quota errors](https://developers.cloudflare.com/workers-ai/platform/errors/)

The unchanged review counts are **4/4** factual correctness, **6/6**
citation validity, **6/6** semantic support of emitted facts, **3/3**
continuity, **0/6** unsupported factual claims and **1/1** appropriate
abstention. Native schema validation was **7/7** on requests that
asked for it. The synthetic exact-match checks passed **2/2**.
Hypothetical reasoning was **0/1**. That case is tracked separately
from factual correctness. Its structured draft did not satisfy the
grounded consistency requirement for status and unanswered components.
The assistant withheld the answer and citations. This was one handled
failure, with zero unhandled failures. The two historical output-limit
cases both stayed within their caps, and only the fabricated-citation
case yielded a validated answer. Overall **7/8** met their case criteria.

The raw replay is `data/gpt-oss-qualification-cloudflare-v1.json`
and the separate claim review is
[`evaluation/gpt_oss_cloudflare_review_v1.json`](../evaluation/gpt_oss_cloudflare_review_v1.json).
The review records the SHA-256 of the raw replay. The original pilot,
labels and all prior provider artifacts remain intact.

Offline Module 11 verification passed 218 tests with two opt-in live
retrieval skips. It exercised Cloudflare's strict-schema request shape,
quota and capacity errors, and a mocked two-turn API conversation that
restored fresh citation IDs and attribution. Ruff lint, formatting and
the Git whitespace check passed.

## Qualification status and recommendation

The eight-case fixture replay was checked offline. The Groq live suite is
pending confirmation of remaining daily tokens. The comparative sample
contains Cloudflare’s full eight-case replay and one Groq connectivity
request. Median and maximum Groq connectivity latency are both
1,151.38 ms for the one smoke observation. It cannot establish a
paired latency ranking against the Cloudflare replay. Groq's historical
Module 5 and 6 results remain separate.

Keep direct Groq GPT-OSS 120B as primary. Cloudflare is explicitly
selectable for testing. Its hypothetical failure leaves it unqualified
for automatic fallback under the existing requirements. There is no
qualified fallback order yet. The Module 11 live verification report
tracks the subsequent Groq and integrated application results.

A subsequent targeted Cloudflare replay reproduced the grounded
validation error and a prompt-only clarification passed the same case.
The original 7/8 run remains on file.
[Targeted replay and integration verification](module11_live_verification.md)
