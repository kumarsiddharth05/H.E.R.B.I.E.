# Module 5 provider feasibility and evaluation

Reviewed the provider documentation and public catalogs before extending
the implementation. The same six exact provider/model pairs below form
the fixed live benchmark. Every generation request needs an account key
and an explicit free-access confirmation for its pair. Consumer
subscriptions are not used as evidence of API entitlement.

| Selected provider | Evaluation model | Free access and structured output evidence |
| --- | --- | --- |
| Groq | `openai/gpt-oss-120b` | **Available on the documented Free plan.** The free limits table lists 30 RPM, 1,000 RPD, 8,000 TPM and 200,000 TPD. The model supports strict JSON Schema and the Chat Completions API needs a Bearer key. The catalog request without credentials returned HTTP 401. [Model](https://console.groq.com/docs/model/openai/gpt-oss-120b) · [Free limits](https://console.groq.com/docs/rate-limits) · [Strict output](https://console.groq.com/docs/structured-outputs) |
| Google Gemini | `gemini-3.8-flash` | **Conditional on region, project and quota.** Google lists this stable model, free standard input and output, and structured-output support. Exact RPM, TPM and RPD are shown for the project in AI Studio. REST authentication uses `x-goog-api-key`. The unauthenticated catalog request returned HTTP 403. [Model and pricing](https://aistudio.google.com/docs/models/gemini-3.8-flash) · [Project limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [REST API](https://ai.google.dev/api/generate-content) |
| OpenRouter | `nvidia/nemotron-3.5-super-vl:free` and `nvidia/nemotron-3-ultra-550b-a55b:free` | **Active public free routes.** Both advertised one NVIDIA endpoint with zero prompt and completion prices. Super VL advertised `response_format` and `structured_outputs`. Ultra advertised neither and is evaluated for reasoning and prompt JSON only. The GPT-OSS 120B free entry returned no serving endpoints. The authenticated key endpoint confirmed the free tier and a 50-request daily allowance. [Super VL](https://openrouter.ai/nvidia/nemotron-3.5-super-vl%3Afree) · [Ultra endpoints](https://openrouter.ai/api/v1/models/nvidia/nemotron-3-ultra-550b-a55b:free/endpoints) · [Free limits](https://openrouter.ai/docs/api_reference/limits) |
| NVIDIA NIM | `nvidia/nemotron-3.5-lightning-30b-a3b` and `nvidia/nemotron-3.5-super-vl-120b-a12b` | **Conditional hosted trials.** Both IDs appeared in the public hosted catalog and both product pages list a free endpoint. The hosted Super VL reference documents `response_format: json_schema`. Hosted native schema support was unverified for Lightning, which is evaluated in text and prompt JSON modes. Developer Program accounts can use trial endpoints with a Bearer key. NVIDIA staff refers to a 40 RPM trial limit. The applicable account/model limit is unverified and should be checked in the signed-in catalog. [Hosted catalog](https://integrate.api.nvidia.com/v1/models) · [Lightning free endpoint](https://build.nvidia.com/nvidia/nemotron-3.5-lightning-30b-a3b/build) · [Super VL hosted API](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b/apireference) · [Developer access](https://docs.api.nvidia.com/nim/docs/run-anywhere) · [Rate-limit guidance](https://forums.developer.nvidia.com/t/api-rate-limit-increase-is-not-granted-by-requesting-it-here/368420) |

Read-only catalog checks establish model listing and route availability.
The Groq catalog returned GPT-OSS 120B with the local bearer key. The
NVIDIA catalog returned both hosted IDs with the local key and also accepts
public requests. Neither catalog response exposed account entitlements or
quota counters. The catalog checks made no generation requests.

## Structured generation and fallback

Native mode sends a schema through Groq strict JSON Schema, Gemini's
schema configuration, a compatible OpenRouter route, or the verified
NVIDIA hosted Super VL interface. OpenRouter uses a single explicit
`:free` model, zero-price routing caps, strict parameter compatibility,
and disabled upstream fallback. The envelope records its serving
provider when returned. Prompt mode supplies schema instructions and
uses JSON syntax mode where configured. Both modes reject output that
fails local Draft 2020-12 validation. An unsupported native mode cannot
silently become prompt mode. An explicitly configured technical fallback
can attempt the same schema request on a compatible provider.

## Evaluation and model recommendation

The [eight pre-authored cases](../evaluation/llm_v1.json) cover instruction
following, supplied-context adherence, insufficient information,
multi-turn compatibility, ordering and arithmetic reasoning, prompt JSON
and native JSON. The runner uses
the same prompts, temperature zero, a 512-token output limit, and no
fallback or retries. It records exact-match results, token usage,
latency, normalized errors and attempts. Use `--max-requests` to cap
inference calls. The runner stops the selected account on authentication,
billing or rate-limit errors. The seven common text and prompt
cases support comparison across the shortlist. The native case is
reported separately and skipped for hosted Lightning and OpenRouter Ultra.

The runner proposes a default only when every shortlisted target returns
complete results on the common cases. A candidate must pass all common
cases and the native JSON case. Among eligible candidates, it selects the
lowest measured median latency on the common cases. A tied result yields
no recommendation. It does not change project configuration.

### Live measurement

Read-only preflight authenticated both configured keys. Gemini's model
lookup returned `gemini-3.8-flash` with the `generateContent` method.
The operator verified the project was on AI Studio's free tier with
at least nine requests remaining. The Gemini model lookup endpoint
does not return the project's billing tier or remaining quota.

OpenRouter's authenticated key endpoint reported 50 free requests
remaining before the smoke tests. After two smoke and 15 evaluation
requests, it reported 17 used, 33 remaining, and zero billed daily
usage. The public catalog had verified both zero-price routes before
inference. Both smoke calls passed and reported NVIDIA as the serving
provider. Automatic retry and fallback were disabled.

The operator confirmed Groq's Free-plan limits in the dashboard and
authorized nine Groq, 17 NVIDIA Free Endpoint and one Gemini Free-tier
request. Groq passed the smoke request and all eight evaluation cases.
The response headers confirmed limits of 1,000 requests per day and
8,000 tokens per minute. The daily counter went from 999 remaining
after the smoke request to 991 after the full suite. The dashboard
also showed 30 RPM and 200,000 TPD. Both direct NVIDIA models passed
the smoke case and returned no quota headers. The operator's signed-in
catalog listed both as Free Endpoints without a remaining-quota counter.

| Live target | Common suite | Evidence | Reasoning | Prompt JSON | Native JSON | Common median latency | Common tokens |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: |
| Groq GPT-OSS 120B | 7/7 | 2/2 | 2/2 | Exact pass | Exact pass | 0.57 s | 1,564 |
| OpenRouter Nemotron 3.5 Super VL | 7/7 | 2/2 | 2/2 | Exact pass | Exact pass | 1.06 s | 1,623 |
| NVIDIA NIM Nemotron 3.5 Super VL | 7/7 | 2/2 | 2/2 | Exact pass | Output limit | 1.07 s | 1,700 |
| OpenRouter Nemotron 3 Ultra | 7/7 | 2/2 | 2/2 | Exact pass | Unsupported on route | 1.84 s | 1,609 |
| NVIDIA NIM Nemotron 3.5 Lightning | 5/7 | 2/2 | 1/2 | Schema valid, values differed | Unverified, skipped | 2.95 s | 2,971 |
| Gemini 3.8 Flash | 6/7 | 2/2 | 2/2 | Schema valid, values differed | Exact pass | 10.78 s | 1,643 |

Evidence combines supplied-context adherence and the required response to
insufficient information. Common totals include reported tokens from any
failed common case. Per-target latency is the median of its seven common
cases. Values are end-to-end measurements from one call per case under
the same benchmark settings. They do not establish sustained capacity
or general model quality.

The direct and routed Super VL targets both passed all seven common
cases. The direct run reported 77 more common tokens and showed a
similar median latency. OpenRouter passed native JSON in 1.45 s with
274 tokens. The direct hosted endpoint accepted the schema request and
hit the 512-token output limit in 3.81 s with 553 total tokens. Local
schema validation could not run. This confirms hosted schema request
acceptance and leaves direct native output reliability unverified at
that budget. Lightning hit the output limit on arithmetic reasoning.
OpenRouter Ultra passed both reasoning cases in 5.96 s and 6.47 s and
passed prompt JSON. Its route does not advertise native schema output.

All 15 NVIDIA evaluation requests and both NVIDIA smoke requests were
sent. No quota, billing or authentication errors occurred. The two
output-limit failures and Lightning's value mismatch explain the NVIDIA
runner's scored exit status. NVIDIA did not expose a remaining allowance
in response headers. Treat both hosted endpoints as trial capacity.
OpenRouter's measured 50 RPD covers its free routes as a shared allowance.
Groq had the largest confirmed daily request budget at 1,000 RPD. Gemini
had 20 RPD per the operator. This evaluation did not stress any free quota.

The initial Gemini smoke request timed out after 20.25 s and returned
no token usage. A separate evaluation used the remaining eight confirmed
free requests with a 60-second timeout and completed all cases without
retries or fallback. Gemini passed seven of eight overall. Its native
case took 33.55 s and reported 381 tokens. The schema-valid prompt JSON
case failed the exact-value check. The eight completed cases reported
2,024 tokens. The initial timeout's usage remains unknown.

The ignored `data/llm-pending-preflight-v3.json` records the catalog
checks. Groq and NVIDIA have separate `data/llm-*-smoke-v3.json` and
`data/llm-*-evaluation-v3.json` records. The previously saved
`data/llm-openrouter-evaluation-v2.json` and
`data/llm-gemini-evaluation-v2.json` retain their SHA-256 checksums.

### Gemini prompt JSON diagnostic

The fixture expects `{"location":"Station Alder","capacity":17}`. Its
schema checks only that `location` is a string and `capacity` is an
integer. The exact-value rubric tests the extraction separately. The
original run saved the pass/fail and validation statuses without the
generated values, so the mismatched field is unknown. The focused rerun
used the same prompt, schema, temperature, output limit and 60-second
timeout. It returned the expected object in 21.80 s with 497 reported
tokens. The mismatch did not recur, and its original cause remains
undetermined. The wording leaves room to read `Station` as part of the
name or as its type. The original score remains 6/7 on common cases.
The operator confirmed a Gemini Free-tier allowance of 20 RPD. The
diagnostic used one call and saved the synthetic output in the ignored
`data/llm-gemini-prompt-diagnostic-v3.json` record.

### Accepted default configuration

Use Groq GPT-OSS 120B as the primary. It passed all eight cases, had
the lowest common median latency and common token total, and had the
largest verified daily allowance. Its native case took 0.73 s and
reported 302 tokens. For requests that require native JSON Schema,
use OpenRouter Super VL first on eligible technical failure and Gemini
Flash second. Both passed the native case. OpenRouter was faster and
had the larger free allowance of the two. Gemini offers a separate
serving provider. The benchmark runner's automatic recommendation was
withheld because Lightning did not return a successful response on
every common case. The recommendation here compares all recorded
results, including that failure.

```dotenv
HERBIE_LLM_PROVIDER=groq
HERBIE_LLM_PROVIDER_ORDER=groq,openrouter,gemini
HERBIE_LLM_FALLBACK=true
HERBIE_GROQ_MODEL=openai/gpt-oss-120b
HERBIE_OPENROUTER_MODEL=nvidia/nemotron-3.5-super-vl:free
HERBIE_GEMINI_MODEL=gemini-3.8-flash
```

For text and prompt JSON, direct NIM Super VL can sit between
OpenRouter and Gemini when the free endpoint is available. Both Super VL
routes use NVIDIA serving, so quota and availability can be correlated.
Keep direct NIM Super VL out of the recommended native JSON chain until
its output budget is separately validated. Ultra is a text and prompt
JSON option behind the same OpenRouter allowance. Authentication,
billing, output-limit and validation failures stop under the current
policy. Following review, the configuration above was adopted as the
default, with exact free-route confirmation required for every pair.

### Reproduction

Use `python evaluation/run_llm.py --smoke` for one exact-text request
per confirmed target and `python evaluation/run_llm.py --output data/llm-evaluation-v1.json`
for the full comparison. The runner uses the fixed pilot IDs above.
Each key and exact `provider:model` pair must be configured beforehand.
The runner records allowlisted rate-limit counters when returned. Token
counts are provider-reported and can use different accounting for
reasoning or other internal tokens.

## Module 11 Cloudflare Workers AI candidate

The optional `cloudflare` adapter selects `@cf/openai/gpt-oss-120b`
through the direct OpenAI-compatible endpoint. It uses
`CLOUDFLARE_LLM_MODEL`, `CLOUDFLARE_ACCOUNT_ID`, and
`CLOUDFLARE_API_TOKEN`. For explicit CLI use, pair
`--provider cloudflare` with the existing confirmed-free target
`cloudflare:@cf/openai/gpt-oss-120b` in
`HERBIE_LLM_FREE_TARGETS`. The adapter sends strict native JSON Schema
when requested and normalizes daily quota and capacity errors
separately. It remains excluded from automatic fallback.
[Module 11 qualification](gpt_oss_120b_qualification.md)
