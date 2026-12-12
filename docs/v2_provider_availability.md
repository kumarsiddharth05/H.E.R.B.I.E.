# V2 manual provider selection

The composer keeps its provider and model selection across reloads. Switching
between routes keeps the same saved transcript. The server holds the exact
provider/model allowlist and credentials. V2 sends Decide and Compose to the
selected route only and never automatically retries on another provider.

The capabilities endpoint reports operational state, inference compatibility
and agent answer quality separately. Ready means the route can run, subject
to live quota. A citation or retrieval failure can affect answer quality
without changing provider access. A historical 429 without a known reset
permits manual retry. A known cooldown blocks calls until it expires.

| Route | Current workspace state |
| --- | --- |
| Groq GPT-OSS 120B | Ready, default. Both V2 stages and transcript persistence verified. Grounding quality remains under review. |
| Cloudflare GPT-OSS 120B | Ready for manual selection. Reused the successful live V2 baseline and the owner-confirmed Workers Free access. |
| SambaNova GPT-OSS 120B | Rate-limited on its last live attempt. Its Free account remains eligible for manual retry. |
| Inferbase GPT-OSS 120B | Authenticated model health reported ready. Credit counters were zero. The key has no assigned policy confirming managed-only routing without fallback, retries, paid guardrails or credit overflow, and the active trial is unverified. No inference was sent. |
| OVHcloud Olala Mini | Public catalog verified zero pricing. The anonymous probe reached the model but exhausted its 128-token completion on reasoning. The subsequent V2 Decide returned HTTP 429, with zero of one annual requests remaining and a retry window ending around January 1, 2027 at 05:30 IST. Compose remains unverified. |
| OVHcloud GPT-OSS 120B | Catalog lists metered prices. Inference remains disabled. |
| Gemini 3.8 Flash and 3.6 Flash | Local credential absent. Use a key tied to a confirmed Free project and approve the exact route. |
| OpenRouter Nemotron 3.5 Super VL | The public catalog returned the explicit zero-price free model. The local credential is absent. The live catalog did not list the GPT-OSS 120B free route during this check. |
| NVIDIA NIM Nemotron 3.5 Super VL and Lightning | Local credential absent. Confirm Free Endpoint access for the exact model before enabling it. |

On the live Groq V2 turn asking about Scarlet Witch in Marvel Comics, Decide
and Compose both ended normally. The app returned HTTP 200 and saved both
messages. Total time was 4.21 s, with 2,041 tokens including 104 reported
reasoning tokens. The answer was displayed as unverified. Inspection exposed
a reference written using Unicode brackets. A deterministic regression now
checks those brackets, validates IDs against request-local evidence and removes
unknown references. Semantic support remains a separate question.

## Regression verification

Pytest reported 241 passed and 2 skipped. All 10 Playwright tests passed
in local Chrome, including switching provider and model within one saved
conversation. Ruff lint, Ruff format and the Vite production build passed.
An in-process FastAPI smoke test checked the application's health and
reported the current status of each model using local configuration.
The smoke test sent no inference requests.

## Configuration

- Run `npm run dev:v2`. To start only the API, run `npm run backend:v2`.
- Free evidence for Groq, Cloudflare and SambaNova is tied to the credential
  in the local ignored qualification file. A key change invalidates that
  evidence. Groq accepts `GROQ_GPT_OSS_120B_API_KEY` when `GROQ_API_KEY` is unset.
- `HERBIE_LLM_FREE_TARGETS` optionally restricts V2 to exact provider and
  model pairs. Adding a pair does not bypass the Inferbase or OVHcloud guards.
  Gemini and NVIDIA routes require exact opt-in after confirming account-level
  Free access. To disable all V2 inference for a local UI smoke test, set the
  value to `disabled-for-local-smoke`.
- OpenRouter uses an explicit `:free` model and a zero maximum price, with
  upstream fallback disabled. OVHcloud rechecks the public Olala price on
  every inference call and never attaches the configured OVHcloud key to that
  request. The Inferbase adapter requires credential-bound free-policy evidence
  and verifies a zero-credit balance before any completion.

Existing Cloudflare, Groq and SambaNova Decide calls keep their native schema
settings. Gemini, OpenRouter, NVIDIA, Inferbase and OVHcloud use the schema as
a prompt and validate the resulting decision locally. Compose remains natural
language. Inferbase and OVHcloud cap completion budgets at 1,024 tokens.

Earlier conversational and benchmark artifacts remain separate.
[Historical V2 qualification](v2_provider_qualification.md)

Official references for access and pricing.
[Inferbase routing](https://inferbase.ai/docs/api/chat-completions),
[Inferbase billing](https://inferbase.ai/docs/organization-and-account/billing),
[OVHcloud pricing](https://www.ovhcloud.com/en-gb/public-cloud/prices/),
[Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing),
[OpenRouter Super VL](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free),
[NVIDIA Super VL](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b/build).

