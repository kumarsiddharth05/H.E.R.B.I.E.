# V3 interface, citations and provider checks

The refinement follows V3 checkpoint `7787c45`. The empty workspace uses
the existing wordmark, the new editorial introduction and four curated
requests. A fresh conversation rotates the requests without inference.
The single composer accepts Enter, preserves Shift+Enter, clears submitted
text immediately and accepts a new draft while the current reply is running.
Unanswered submissions are held per conversation in the browser session,
with retry and dismissal. A retry after an uncertain response checks the
saved transcript first. Successful turns still use the existing backend
transaction and saved continuity data.

Conversation actions live on the sidebar item. Use right-click, Shift+F10,
the context-menu key, or the touch overflow button. The menu is clamped to
the viewport. Rename applies to the selected row, and deletion requires
confirmation. The active provider and conversation title remain in the
header. The response avatar and favicon now share one production asset.

## Citation pipeline

The earlier V3 log proved retrieval had returned Knull's publication history.
It recorded an empty output block and no accepted citation, but did not
preserve the original model marker. It could not distinguish an absent
reference from a detached or malformed one. The first new browser run
reproduced the gap with the correct publication-history chunk in Compose
and an explicit `source_quote_rejected` diagnostic. The model finished
normally. No citation reached serialization or storage, so the frontend
had nothing to show.

Compose uses short request-local passage IDs. An immediately following
reference-only block can complete an explicitly sourced block. A bare marker
next to general prose cannot change its evidence status. For a brief request
to quote a source, the same Compose call can select one sentence ID from a
bounded schema. The server resolves that ID to the retrieved text, checks
the requested scope and constructs the quote and citation from that record.
There is also an explicit unavailable choice. Unknown IDs and unsupported
exact-universe quotes fail closed. This path does not add a model call.

Continuity and grounding metadata remain in the API and saved messages.
The ordinary transcript expresses caveats in prose and shows numbered
references without status badges. Wikipedia is identified as the secondary
source in the inspector. The issue named by a quoted passage does not imply
direct inspection of that comic. Titles, excerpts, revisions, attribution
and license come from retrieval metadata. The panel opens alongside the
conversation on desktop and as a dialog on mobile.

## Provider investigation

The read-only audit matched the effective local environment and checked each
available credential against official model or account endpoints. HTTP 200
from a public catalog does not establish account-level inference access.
Usage plans, provider credentials and automatic fallback settings were left
intact. Historical calibration and browser evidence are preserved in
`data/v3-refinement/` and the earlier V3 artifacts.

| Provider and model | Disposition and actual evidence | Required action or recommendation |
| --- | --- | --- |
| Groq · GPT-OSS 120B | Operational. The authenticated catalog returned HTTP 200 and listed the active model with a 131,072-token context window. The current key matches the recorded Free confirmation. The fresh browser opened a Loki discussion and completed Decide and prose Compose. Groq also handled the focused Knull checks. [Rate limits](https://console.groq.com/docs/rate-limits) | Retain as default. Groq lists Qwen 3.8 27B in its rate-limit table as an alternative to qualify separately. |
| Cloudflare · Workers AI GPT-OSS 120B | Operational with intermittent latency and routing limitations. Account-scoped catalog HTTP 200 and current Workers Free confirmation. The browser switch retained the Loki discussion. The first follow-up was incorrectly classified as a social reply. Prior Compose hit the configured 20-second read limit once and later completed normally. There was no evidence of rejected parameters or context overflow. V3 retains its existing 28-second setting. The final Knull follow-up completed both stages and returned one checked quote in the same conversation. [Model and request configuration](https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/) · [Free allowance](https://developers.cloudflare.com/workers-ai/platform/pricing/) | Retain for manual selection. Explicit source requests now go through retrieval and Compose even if Decide suggests a short reply. |
| SambaNova · GPT-OSS 120B | Billing blocked for this key. The authenticated catalog still returned HTTP 200 and listed the model. One minimal Free-attested request returned HTTP 402 with a billing-related error and no quota or reset headers. The earlier 429 also had no headers, so its window is unknown. The current plans page describes a payment-method and credit gate even under Free. The documented Gemma 4 31B alternative does not establish free account entitlement. [Plans](https://cloud.sambanova.ai/plans) · [Published model limits](https://docs.sambanova.ai/docs/en/models/rate-limits) | Retain the integration and show the billing restriction for this credential. Do not retry on a timer. Revisit only with independently confirmed zero-cost access. Existing temporary 429 handling remains retryable. |
| Inferbase · managed GPT-OSS 120B | Blocked by unverified billing conditions. The key returned HTTP 200 for the model catalog and credits, with zero balance, included, purchased and held amounts. The account's remaining managed trial allowance and effective routing policy were not established. The documented request scope can pin managed inference, while BYOK usage is billed by the upstream provider. No completion was sent. [Managed scope](https://inferbase.ai/docs/api/chat-completions) · [Trial and billing](https://inferbase.ai/docs/organization-and-account/billing) | Retain disabled. Confirm an active managed trial with remaining requests and assign a managed-only key policy with no fallback, paid guard checks or credit overflow. |
| OVHcloud · Olala Mini / GPT-OSS 120B | Olala remains temporarily unavailable on the verified anonymous route. The public catalog returned zero input and output pricing. The prior 429 reported zero of one annual requests remaining and a reset near January 1, 2027 at 05:30 IST. The configured token returned HTTP 401 on the authenticated catalog. GPT-OSS is metered. Authenticated free allocation is unverified. [Olala API](https://www.ovhcloud.com/asia/public-cloud/ai-endpoints/catalog/olala-v1-0-mini-7a1b/) · [Pricing](https://www.ovhcloud.com/en-gb/public-cloud/prices/) | Keep anonymous Olala disabled until the reported reset. Recheck with a valid AI Endpoints token and explicit free entitlement if available. Keep metered GPT-OSS disabled. |
| Google Gemini · 3.8 Flash / 3.6 Flash | Requires user configuration. No effective `GEMINI_API_KEY`. Flash free pricing is published for eligible projects. No authenticated model or inference access could be verified. [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) | Set a key for a verified Free Tier project and allow the exact model pair. Retain the candidates. |
| OpenRouter · Nemotron 3.5 Super VL `free` | Requires user configuration. The public catalog returned HTTP 200 and confirmed the zero-price route. No effective `OPENROUTER_API_KEY`. Free endpoints have their own limits. The adapter retains its zero max-price setting and disables provider fallback. [Model route](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free) · [Limits](https://openrouter.ai/docs/api_reference/limits) | Supply a key with access to the free route. Retain the candidate. |
| NVIDIA NIM · Nemotron 3.5 Super VL / Lightning | Requires user configuration. No effective `NVIDIA_API_KEY`. The official Super VL build page advertises a free prototype endpoint. Account allowance and exact model permissions are unverified. [NVIDIA Build](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b/build) | Generate a key with access to the free prototype endpoint and allow the exact model pair. Retain both candidates pending a bounded test. |

The account reports above contain no credentials. No metered model, paid
activation or automatic fallback was used.


## Live browser verification

The test server ran via `npm run dev:v3` with isolated conversation storage.
Chrome opened the homepage, loaded the shared favicon, submitted a curated
request, switched providers in the saved discussion, renamed a conversation
from its right-click menu, and deleted it with confirmation. Typed and
curated requests cleared the composer at submission. Desktop and mobile
source panels were opened, dismissed and reopened after a page reload.

| Turn | Provider | HTTP | End-to-end | Tokens | Accepted citations |
| --- | --- | --- | --- | --- | --- |
| Loki and free will, launched from the homepage | Groq | 200 | 6.02 s | 3,892 | 0 |
| Contextual Loki follow-up in the same conversation | Cloudflare | 200 | 3.19 s | 673 | 0 |
| Knull's comic debut, requesting a supporting quote | Groq | 200 | 4.31 s | 1,620 | 1 |
| Who created him, with a quote from the retrieved Knull source | Cloudflare | 200 | 7.68 s | 1,496 | 1 |

Both grounded turns ran Decide and Compose. The checked sentence explicitly
names *Venom* vol. 4 #3 and identifies Donny Cates and Ryan Stegman.
The chosen supporting passage was the lead of Wikipedia's Knull article,
revision 1389199450. The citation inspector accurately identifies that source.
The exact-quote path establishes the displayed text is contained in the
retrieved passage. Paraphrase relevance and complete coverage of longer
interpretive answers still require separate evaluation.

[Homepage](../data/v3-refinement/homepage.png) ·
[Active conversation](../data/v3-refinement/active-conversation.png) ·
[Context menu](../data/v3-refinement/conversation-menu.png) ·
[Source details](../data/v3-refinement/source-panel.png) ·
[Mobile source details](../data/v3-refinement/source-mobile.png)

## Regression checks

The final backend run passed 247 tests with 2 skipped. The offline Chrome
suite passed all 10 tests, including mobile history, source inspection,
right-click and keyboard conversation actions, and retained quota failures
with a manual retry. The Vite production build, Ruff lint and Ruff format
checks passed. The production HTML references the packaged shared favicon.
