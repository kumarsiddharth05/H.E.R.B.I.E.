# V3 inference corrective pass

The top-right selector exposes all 17 registered model routes. Configuration,
the free-access allowlist and account evidence, authentication, billing
restrictions, and active cooldowns still govern whether a route can be used.
The application can record qualification on a substantive ordinary turn.
Qualification remains diagnostic, and changing routes keeps the conversation.

| Provider | Routes |
| --- | --- |
| Groq | GPT-OSS 120B, GPT-OSS 20B, Qwen 3.8 27B |
| Cloudflare | GPT-OSS 120B, GPT-OSS 20B |
| Google Gemini | Gemini 3.8 Flash, Gemini 3.6 Flash, Gemini 3.1 Flash-Lite, Gemma 4 31B |
| NVIDIA NIM | Nemotron Ultra 550B, Nemotron Super VL 120B, Nemotron Lightning 30B, MiniMax M3.1 Flash, Mistral Large 4 1T |
| OpenRouter (free routes) | Nemotron Ultra 550B, Nemotron Super VL, Nemotron Lightning |

## Failure diagnosis

Production NVIDIA trace `58e29a351faa` completed Decide in 10.863 s
with 692 input tokens, 295 completion tokens including 177 reasoning tokens,
and a `stop` finish. Compose failed at 40.017 s. Gemini trace
`5ad8f78f26ba` completed Decide in 15.738 s with 521 input tokens,
157 completion tokens including 76 reasoning tokens, and a `stop` finish.
Compose failed at 31.992 s. Gemini trace `b745c7ac8be6` failed during Decide
at 32.264 s. The old stage settings were 40 s for direct NVIDIA and 32 s for
Gemini. The old logs had no input or output usage for the timed-out calls and
did not distinguish connection from read timeout. The failure times matched the
old transport settings. They cannot establish provider queueing time,
generation time, or exhaustion of any completion budget. The browser fetch
and local Vite proxy had no separate turn deadline configured.

Earlier successful qualification used the same initial Knull question.
NVIDIA Decide and Compose took 4.044 s and 7.359 s and used 684 and 1,262 input
tokens. Gemini took 3.761 s and 2.293 s and used 348 and 1,231 input tokens.
Those earlier full turns took 14.224 s and 8.718 s respectively. The different
timings observed on later conversations demonstrate that those calls did
not establish production latency.

## Requests and timeouts

| Request component | Before | After |
| --- | ---: | ---: |
| Decide system prompt | 1,167 UTF-8 bytes | 702 UTF-8 bytes |
| Compose system prompt | 2,703 UTF-8 bytes | 1,169 UTF-8 bytes |
| Decide transcript entries | 5,400 bytes | 2,300 bytes |
| Compose transcript entries | 5,400 bytes | 3,800 bytes |
| Standard Compose passage text | 5,200 bytes, up to 6 passages | 3,600 bytes, up to 4 passages |

The transcript and passage numbers are local budgets on entry or passage
content, plus JSON framing. They are not tokenizer counts. Brief and deep
passage selection remain bounded at 2,200 and 5,200 bytes. Compose omits
routing metadata and uses passage IDs for ordinary synthesis. Explicit quote
requests can still choose a request-local sentence. Wire logs record the
JSON body size including routing-schema overhead, the component byte counts,
and provider-reported tokens when returned. The previous implementation did
not store exact wire, transcript or evidence byte lengths.

| Route | Decide before → after | Compose read inactivity before → after | Compose caps, brief / standard / deep |
| --- | --- | --- | --- |
| Gemini 3.6 Flash | 32 → 45 s, 1,024 → 640 tokens, low → minimal thinking | 32 → 65 s | 1,280 / 2,048 / 3,072, low thinking |
| NVIDIA Ultra direct | 40 → 50 s, 1,536 → 640 tokens, default → thinking disabled | 40 → 80 s | 2,048 / 3,072 / 4,096, provider default thinking |

NVIDIA disables thinking via the model-specific `chat_template_kwargs` for
Decide only. Gemini uses its native thinking level and JSON Schema. NVIDIA
Ultra uses prompt-based routing JSON with local schema validation. Groq
GPT-OSS retains low reasoning for Decide. Other registered providers retain
their existing stage caps and request parameters.

The V3 local launcher defaults to a 145 s whole-turn deadline and an 80 s
upstream inactivity ceiling. Set `HERBIE_API_REQUEST_TIMEOUT` and
`HERBIE_API_UPSTREAM_TIMEOUT` to override those values.
`HERBIE_API_MODEL_TIMEOUTS` accepts a JSON object mapping an exact
`provider:model` to `[decide_seconds, compose_seconds]` within the global
limits. HTTP connect is bounded at 10 s or the remaining stage allowance,
whichever is lower. The stage allowance is a transport inactivity setting.
The API independently enforces the total deadline. Diagnostics distinguish
connect, pool, write inactivity and read inactivity, and record time to
response headers, first decoded response bytes and full body when available.
For non-streaming providers those timestamps do not measure first generated
token or separate queue and generation time.

Social turns still use one semantic Decide call and skip Compose. A
keyword-only fast path would misroute greetings followed by a question or
contextual follow-ups. Invalid Decide responses stop at that stage. There is
no retry or provider switch. The UI displays the current server-reported
stage and can request cooperative cancellation. An already submitted
provider request may finish and count against quota. Cancellation prevents
later stages and persistence if the commit has not already passed its
final deadline check. Progress polling does not consume inference. Compose
is buffered because the existing final parser reconstructs and validates
citations before publishing text. Genuine streaming needs a separate
validated incremental response design.

[Gemini thinking controls](https://ai.google.dev/gemini-api/docs/thinking) ·
[NVIDIA Ultra API reference](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b/apireference) ·
[Groq reasoning controls](https://console.groq.com/docs/reasoning) ·
[HTTPX timeout semantics](https://www.python-httpx.org/advanced/timeouts/)

## Live replay

Used the production chat endpoint with isolated SQLite conversations and
the existing Upstash corpus. The same opening question was used on both
routes. The NVIDIA follow-up asked what role Knull played in Venom's origin.
Times below are full turn or stage wall time, including local overhead.
Tokens are provider-reported input / output (reasoning).

| Route and turn | Decide time and tokens | Compose time and tokens | Full turn |
| --- | --- | --- | --- |
| Gemini 3.6, first run | 1.237 s, upstream HTTP 503 | Skipped | 1.784 s |
| NVIDIA Ultra, opening | 2.637 s, 558 / 53 (0) | 11.823 s, 770 / 370 (255) | 16.245 s, HTTP 200 |
| NVIDIA Ultra, contextual follow-up | 2.652 s, 682 / 79 (0) | 15.787 s, 1,430 / 672 (297) | 20.351 s, HTTP 200 |
| Gemini 3.6, manual confirmation | 45.412 s, read inactivity before headers | Skipped | 45.996 s, HTTP 504 |
| NVIDIA Ultra, citation confirmation | 1.867 s, 558 / 53 (0) | 10.224 s, 671 / 392 (284) | 14.420 s, HTTP 200 |

All six successful NVIDIA stages returned `stop`. In the citation confirmation,
NVIDIA's first body bytes arrived at 1.765 s for Decide and 10.219 s for Compose.
The request bodies were 2,764 and 2,997 bytes. Compose sent 1,238 bytes of
serialized evidence and no transcript entries for the initial turn. In the
earlier follow-up, serialized evidence was 3,517 bytes, and each stage carried
433 bytes of serialized transcript. The Gemini confirmation sent 2,256 bytes
and received no headers or usage. Its first run returned HTTP 503 after
1.203 s to headers. There is no evidence from this pass of a successful
Gemini turn after the changes.

The first NVIDIA answer identified *Venom* vol. 4 #3 as Knull's first published
appearance. The follow-up retained the referent of “he”, discussed his role
in creating the symbiotes, and called out missing evidence for the specific
Venom symbiote's history. Both answers used parenthesized sentence IDs in
ordinary sourced prose and retained no validated citations. Treat those
claims as unverified, particularly the follow-up's adaptation detail. The
correction stopped supplying quote IDs unnecessarily and recognizes
parenthesized passage IDs without upgrading general knowledge or accepting
unknown references. The targeted recheck cited the request-local Knull
publication-history passage. The returned optional follow-up heading was
cleaned up offline and covered with a regression test. OpenRouter Ultra's
citation path uses the same parser and is covered offline. It was not
replayed live after the correction.

Eight live inference HTTP requests were attempted outside the sandbox
(6 NVIDIA, 2 Gemini); 6 provider completions were confirmed. Gemini usage
was unavailable for both requests. Two preliminary sandbox-only connection
attempts ended before provider response. No full model rerun, automatic
retry, or paid inference was requested. The sanitized local artifacts are
`data/v3-models/corrective-live-replay.json` and
`data/v3-models/corrective-citations.json`, with matching diagnostic logs.
NVIDIA completed this sample at usable latency. Its sustained reliability
and citation consistency remain unverified. Gemini 3.6 remains manually
selectable, with no reliability claim from this replay.

## Regression verification

The backend suite passed 255 tests with 2 skipped live tests. Ruff lint and
format checks passed. All 11 Chrome workspace tests passed, including
ordinary turns with a pending model selected from the header.
The local capability endpoint exposed 17 configured routes across five
providers without issuing inference requests. A ready capability at startup
indicates local eligibility. Availability failures are recorded when the
selected route is used.
