# V3 multi-model inference

V3 reuses the existing cloud adapters, two-stage conversational pipeline,
saved history and source validation. The user supplied 26 standalone attempts
over 22 distinct routes, including 17 complete responses. Those standalone
attempts were not repeated here. Groq GPT-OSS 120B remains the default.

## Registered models and configured caps

Every row below has user-supplied standalone evidence. **Qualified** means
that this exact route has existing or new evidence of a saved HERBIE turn
with complete Decide and Compose. **Pending** means standalone inference
has been verified and an application turn is still needed. Experimental
models retain their own designation even after a successful trial.
Reasoning tokens count toward the output caps. Compose caps are ordered
brief, standard and deep. Per-stage timeout caps remain subject to the
server's configured upstream ceiling and remaining whole-turn deadline.

| Provider | Exact model | App status | Standalone time | Decide | Compose | JSON mode | Reasoning control | Stage cap |
| --- | --- | --- | ---: | ---: | --- | --- | --- | ---: |
| Groq | `openai/gpt-oss-120b` | Qualified | 2.32 s | 640 | 672 / 1,152 / 2,112 | native | low | 28 s |
| Groq | `openai/gpt-oss-20b` | Pending | 1.70 s | 640 | 672 / 1,152 / 2,112 | native | low | 28 s |
| Groq | `qwen/qwen3.8-27b` | Pending | 1.40 s | 640 | 672 / 1,152 / 2,112 | native | none | 28 s |
| Cloudflare | `@cf/openai/gpt-oss-120b` | Qualified | 3.83 s | 640 | 672 / 1,152 / 2,112 | native | low | 28 s |
| Cloudflare | `@cf/openai/gpt-oss-20b` | Pending | 3.23 s | 640 | 672 / 1,152 / 2,112 | prompt | low | 28 s |
| Google Gemini | `gemini-3.8-flash` | Pending | 16.20 s | 1,024 | 1,280 / 2,048 / 3,072 | native | low | 35 s |
| Google Gemini | `gemini-3.6-flash` | Qualified | 5.71 s | 1,024 | 1,280 / 2,048 / 3,072 | native | low | 32 s |
| Google Gemini | `gemini-3.1-flash-lite` | Pending | 3.29 s | 768 | 1,024 / 1,536 / 2,304 | native | minimal | 28 s |
| Google Gemini | `gemma-4-31b-it` | Experimental · pending | 36.00 s | 1,536 | 2,048 / 3,072 / 4,096 | prompt | Provider default | 50 s |
| NVIDIA NIM | `nvidia/nemotron-3-ultra-550b-a55b` | Qualified | 8.02 s | 1,536 | 2,048 / 3,072 / 4,096 | prompt | Provider default | 40 s |
| NVIDIA NIM | `nvidia/nemotron-3.5-super-vl-120b-a12b` | Pending | 18.92 s | 4,096 | 4,096 / 4,096 / 6,144 | native | Provider default | 45 s |
| NVIDIA NIM | `nvidia/nemotron-3.5-lightning-30b-a3b` | Pending | 9.98 s | 4,096 | 4,096 / 4,096 / 6,144 | prompt | Provider default | 45 s |
| NVIDIA NIM | `minimaxai/minimax-m3.1-flash` | Experimental · pending | 43.26 s | 4,096 | 4,096 / 4,096 / 6,144 | prompt | Provider default | 50 s |
| NVIDIA NIM | `mistralai/mistral-large-4-1t-a52b` | Experimental · pending | 43.38 s | 3,072 | 4,096 / 4,096 / 6,144 | prompt | Provider default | 50 s |
| OpenRouter | `nvidia/nemotron-3.5-super-vl:free` | Pending | 5.76 s | 4,096 | 4,096 / 4,096 / 6,144 | native | Provider default | 42 s |
| OpenRouter | `nvidia/nemotron-3-ultra-550b-a55b:free` | Qualified | 8.73 s / 13.32 s | 1,536 | 2,048 / 3,072 / 4,096 | prompt | Provider default | 40 s |
| OpenRouter | `nvidia/nemotron-3.5-lightning:free` | Pending | 8.62 s | 4,096 | 4,096 / 4,096 / 6,144 | prompt | Provider default | 42 s |


Groq and Cloudflare keep their existing 120B budgets and low or medium
reasoning settings. The separate 20B routes are explicit V3 selections.
Gemini uses its native Developer API, a native schema when supported, and
a prompt-compatible user message for Gemma. Visible content excludes thought
parts. Total output usage includes thought tokens; the trace also records
the visible token count. NVIDIA and OpenRouter return final content separately
from reasoning. Output stopped by the length limit is incomplete, and
reasoning-only or empty output fails. V3 logs the requested model and
returned model separately, including supported upstream aliases. In the
user's standalone test, NVIDIA Super VL returned
`private/nvidia/nemotron-3.5-super-120b-a12b` for the public Super VL model.
The registry exposes upstream streaming capability; the application buffers
both stages for validation and currently sends non-streaming requests.

[Groq structured outputs](https://console.groq.com/docs/structured-outputs) ·
[Groq reasoning controls](https://console.groq.com/docs/reasoning) ·
[Workers AI GPT-OSS 20B](https://developers.cloudflare.com/ai/models/%40cf/openai/gpt-oss-20b/) ·
[Gemini thinking controls](https://ai.google.dev/gemini-api/docs/thinking) ·
[NVIDIA Ultra endpoint](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b) ·
[OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

## Bounded live qualification

The only new live inference was one `/api/v1/chat` turn per new provider,
using the actual V3 SQLite store and Upstash retrieval. A request guard
counted outbound completions and limited each provider to two. No minimal
connectivity requests, standalone repeats or retry loops were run. All six
stages returned HTTP 200 and stopped normally.

| Model | End-to-end | Decide / Compose | Total tokens | Reasoning tokens | Accepted citations |
| --- | ---: | --- | ---: | ---: | ---: |
| `gemini-3.6-flash` | 8.72 s | 3.76 s / 2.29 s | 2,033 | 375 | 1 |
| `nvidia/nemotron-3-ultra-550b-a55b` | 14.22 s | 4.04 s / 7.36 s | 2,330 | 253 | 0 |
| `nvidia/nemotron-3-ultra-550b-a55b:free` | 17.25 s | 6.43 s / 8.56 s | 2,381 | 323 | 0 |


Gemini cited the exact Wikipedia sentence supporting Knull's debut in
*Venom* vol. 4 #3. Both Ultra routes completed a substantive answer and
passed the decision contract. Their Compose output placed an optional quote
marker on the next line without a blank separator, leaving a marker and
zero accepted citations. The parser now recognizes that boundary without
accepting an unknown evidence ID. A regression checks both an allowed and
an invented reference. No additional live calls were spent on that fix.
The Ultra routes are application-qualified for this exercised pipeline;
their live citation reliability remains open. This single question per
provider is not a cross-model quality benchmark.

## Free routing and manual tests

The user reconfirmed free access for the locally configured keys and
registered routes. Their confirmation is recorded against the exact model
and credential in ignored local evidence. OpenRouter uses only exact
`:free` routes, pins provider fallback off, caps prompt, completion and
per-request prices at zero and sends text without paid tools or modalities.
Its two responses reported zero cost and `is_byok: false`. The other two
providers do not return equivalent price metadata for these calls, so their
free account scope rests on the user's confirmation. V3 never uses the
legacy provider order to retry another route. Billing-restricted and
unverified routes stay excluded from the normal selector.

The selector groups qualified routes by provider. The eight excluded
routes in the brief remain out of the normal selector: Gemini 2.5 Flash,
OpenRouter Gemma and Muse, NVIDIA Kimi and GLM, SambaNova, Inferbase and
OVHcloud. The previous provider report preserves the latter three
diagnoses. Temporary unavailability is not proof of incompatibility.
[Prior provider dispositions](v3_interface_and_providers.md)

1. From the repository root, run `npm run dev:v3` and open the local workspace.
2. Open **Settings → Model settings** and click **Test** beside a pending
   model. The composer identifies the next message as a test. Unavailable
   routes show the current configuration or quota reason.
3. Ask a Marvel question that needs a substantive answer, rather than just a
   greeting. The test uses the current conversation or creates one when
   submitted from the homepage. A complete Decide and Compose turn persists
   qualification for that credential. An incomplete response, a routing
   failure or a social reply that skips Compose leaves the route pending.
4. Use the provider-grouped selector for qualified routes. Experimental routes
   stay in Model settings. Switching uses the same conversation history.

Existing workspace credentials require no duplicate keys. A new
installation can use the exact credential names from the environment template.
Confirm free eligibility and add exact `provider:model` pairs to
`HERBIE_LLM_FREE_TARGETS` when no local attestation exists. An explicit
allowlist narrows the set of usable routes. It does not mark a route as
application-qualified. Keep local credentials and the qualification file
outside Git.

Live traces and results are in the ignored `data/v3-models/` directory.


## Verification artifacts

The backend regression run passed 252 tests with 2 skipped. The mocked Chrome
suite passed all 11 tests. The live-configuration Chrome check also passed,
with chat requests blocked during screenshot capture. Ruff lint and Ruff
format checks covered `src`, `tests` and `evaluation`. The production
frontend build passed.

[Qualified selector](../data/v3-models/qualified-model-selector.png) ·
[Pending and experimental settings](../data/v3-models/pending-models.png) ·
[Explicit test selection](../data/v3-models/manual-test-selection.png)
