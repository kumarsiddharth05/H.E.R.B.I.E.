# V2 provider expansion

This report preserves the earlier discovery and qualification runs.
[Current provider availability and configuration](v2_provider_availability.md)

The working Markdown conversation checkpoint is `e93ad1a`. Provider discovery
used read-only GET requests. On December 12, 2026, the owner confirmed the
Groq, SambaNova and Inferbase plan types but could not establish remaining
quota. The owner directed us to reuse historical Cloudflare results.
This expansion sent zero inference requests.

## Account and route findings

| Provider | Endpoint and exact GPT-OSS model | Observed account access and free eligibility | Outcome |
| --- | --- | --- | --- |
| Cloudflare Workers AI | Account-scoped `https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions`, `@cf/openai/gpt-oss-120b` | Historical working bearer-authenticated V2 turns and verified Workers Free. 10,000 daily neurons reset at 00:00 UTC. Current balance unverified. | Existing qualified preview, with historical grounding and output-budget limitations. |
| Groq | `https://api.groq.com/openai/v1/chat/completions`, `openai/gpt-oss-120b` | The fresh key returned HTTP 200 from the authenticated model catalog. No quota headers appeared on that GET. Owner confirmed Free with published limits of 30 RPM, 1,000 RPD, 8,000 TPM, and 200,000 TPD. Remaining balance and reset unverified. | Temporarily blocked for fresh-key V2 qualification. |
| SambaNova | `https://api.sambanova.ai/v1/chat/completions`, `gpt-oss-120b` | Authenticated catalog returned HTTP 200 and advertised the exact model. No request quota headers appeared on that GET. Owner confirmed Free, with 20 RPM, 20 RPD and 200,000 TPD. Remaining balance and reset unverified. SambaCloud documents preview-only model availability. | Adapter implemented and tested offline. Live qualification blocked on remaining free quota. |
| Inferbase | `https://api.inferbase.ai/api/v1/inference/chat/completions`, `openai-gpt-oss-120b` | Catalog returned HTTP 200 and public health reported ready. The authenticated credits endpoint returned HTTP 200, but the inspected fields did not establish a credit balance or overflow setting. Owner confirmed Free but could not verify an active managed trial, managed-only routing, fallback settings, guardrails or remaining headroom. | Temporarily blocked. Catalog and health alone establish neither zero cost nor independent serving capacity. |
| OVHcloud | `https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions`, `gpt-oss-120b` | Bearer-authenticated model discovery returned HTTP 401. OVHcloud publishes input and output prices for the authenticated route. No free allowance or authenticated eligibility was established. | Rejected for this zero-cost qualification. |

Inferbase documents a managed catalog that can run on its provider accounts or
connected customer accounts. A model name by itself does not prove a distinct
upstream. The serving provider for this key remains unknown. Published Free
allowances are a 10-day managed trial capped at 50 daily and 10 minute requests,
8,192 input and 1,024 output tokens per request, and 5,000 monthly requests.
Daily limits reset at 00:00 UTC. The monthly allowance resets on the first at
00:00 UTC. Separate read-only gateway headers showed a limit of 200 and
remaining counters of 197–199. These did not establish managed inference
allowance. Inferbase can use credits past free limits when configured and
can charge for paid guardrails. Free trial capacity and managed-only routing
must be demonstrated before any inference integration can be enabled.

Groq serves directly on GroqCloud and advertises 131,072 context tokens and
65,536 completion tokens for this model. Its Chat Completions adapter uses
`max_completion_tokens`, explicit reasoning effort and hidden reasoning.
SambaNova independently serves through SambaCloud on its RDU infrastructure.
Its catalog response advertised 131,072 maximum completion tokens. Account
context limits were not established independently. Its adapter uses
`max_tokens`, low/medium effort in the app, and vendor JSON Schema with local
validation. Provider-side strict schema enforcement remains unverified.
SambaNova publishes minute/day remaining and reset headers. Groq publishes
request/day and token/minute headers. The runtime surfaces normalized headers
when they are actually supplied. Cloudflare independently hosts the model in
Workers AI, advertises a 128,000-token context and accepts low through high
effort. The provider does not publish an independently verified maximum
completion cap for this route. OVHcloud advertises approximately 131K context,
structured outputs, and low/medium/high effort through `max_tokens`. Its
authenticated completion limit, inference quota, reset and usage metadata
could not be verified. These are first-party serving routes, independent of
the Inferbase gateway.

[Groq model and limits](https://console.groq.com/docs/model/openai/gpt-oss-120b) ·
[Groq rate limits](https://console.groq.com/docs/rate-limits) ·
[SambaNova model](https://sambanova.ai/blog/start-building-with-lightning-fast-gpt-oss-120b-on-sambacloud) ·
[SambaCloud limits](https://docs.sambanova.ai/docs/en/models/rate-limits) ·
[Inferbase billing](https://inferbase.ai/docs/organization-and-account/billing) ·
[Inferbase routing](https://inferbase.ai/docs/api/routing) ·
[OVHcloud model and parameters](https://www.ovhcloud.com/en-sg/public-cloud/ai-endpoints/catalog/gpt-oss-120b/) ·
[OVHcloud catalog pricing](https://www.ovhcloud.com/en/public-cloud/ai-endpoints/catalog/) ·
[Cloudflare model](https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/) ·
[Cloudflare Free limits](https://developers.cloudflare.com/workers-ai/platform/pricing/).

## Application behavior

The V2 selector enumerates the exact routes, shows disabled candidates and
their qualification or failure state, and saves the selected provider in
browser storage. The server holds qualification and sanitized last-attempt
metadata, including cooldown, latency and observed quota headers. It never
polls providers while rendering the selector. New direct routes require the
exact free allowlist plus local qualification evidence tied to the current
credential. The local record is ignored by Git; fingerprints are never
printed or returned by the API. Inferbase and OVHcloud remain discovery-only
until their free routing constraints are established. There is no automatic
provider fallback. Retrieval, prompt composition, citation validation and
conversation persistence stay shared.

The bounded qualification CLI uses one plain generation, the real V2 Decide
schema, and two actual API turns in an isolated SQLite conversation. The two
representative questions are about Doctor Doom and Reed Richards. It uses
at most six requests with an account-attested reserve. Live requests are
not part of the test suite. For later qualification after quota confirmation:

```powershell
node scripts/python.mjs -m evaluation.qualify_v2_provider sambanova --discover
node scripts/python.mjs -m evaluation.qualify_v2_provider sambanova --confirm-free --remaining-requests 6 --remaining-tokens 12000
```

The second command attests the route, plan and remaining quota. The same
procedure supports Groq. Cloudflare uses `--remaining-neurons 500`.
Discovery and response artifacts remain local. Structured completion and
persistence checks establish technical readiness; compare factual quality
and semantic citation support from the recorded text before any later
automated provider recommendation. Worker startup remains
`npm.cmd run dev:v2`. The app still requires the explicit
`HERBIE_LLM_FREE_TARGETS` entry once a route is qualified.

## Local verification

Python regression passed with 238 tests and two live tests skipped. The
10 Chrome tests passed, including switching from Cloudflare to SambaNova in
one mocked conversation and restoring the selection on reload. Ruff and the
production build passed. A Windows startup smoke check launched the FastAPI
backend and Vite, then verified the five provider entries through the
frontend proxy with hosted inference disabled.

## Observed conversation sample

Existing Cloudflare transcript text includes “Doctor Doom, whose real name is
Victor von Doom, is one of Marvel’s most iconic super-villains.” That saved
Doom turn used 1,154 total tokens and was labeled unverified. Its elapsed
latency was not retained in transcript metadata. In the earlier hardened
Pepper Potts conversation, the exploration completed in 23.24 s end to end
with 107 completion tokens for Decide and 1,152 at the Compose output limit;
the partial answer was saved. “How did she become Rescue?” resolved Pepper
correctly in 9.69 s, with 560 prompt and 479 completion tokens. No separate
reasoning count was supplied, and both answers included unsupported details.
These are historical observations from a different prompt sequence, so they
do not support a provider ranking. There are no new-provider generated
answers or latency measurements in this expansion.
