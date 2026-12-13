import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import type { AssistantResponse, Conversation, Message } from "../src/api";

const threads = [
  { id: "thor", title: "Thor and Mjolnir", created_at: "2026-12-12T00:00:00Z", revision: 1 },
  { id: "scarlet", title: "Scarlet Witch across continuities", created_at: "2026-12-11T00:00:00Z", revision: 1 },
  { id: "doom", title: "Doctor Doom in Earth-616", created_at: "2026-12-10T00:00:00Z", revision: 1 },
];

const answer: AssistantResponse = {
  status: "supported", continuity: { media: ["marvel_comics"], universes: [], status: "explicit", explicit_filter: "marvel_comics" },
  clarification: null, abstained: false, unanswered: [],
  claims: [{ kind: "fact", text: "Thor wields a hammer called Mjolnir.", refs: ["E1", "E2"] }],
  citations: [
    {
      id: "E1", title: "Thor (Marvel Comics)", source_url: "https://en.wikipedia.org/wiki/Thor_(Marvel_Comics)",
      revision_id: 123456, continuity: "marvel_comics", section: "Lead", license: "CC BY-SA 4.0",
      license_url: "https://creativecommons.org/licenses/by-sa/4.0/", attribution: "Wikipedia contributors",
      attribution_url: "https://en.wikipedia.org/wiki/Thor_(Marvel_Comics)?action=history",
    },
    {
      id: "E2", title: "Mjolnir (comics)", source_url: "https://en.wikipedia.org/wiki/Mjolnir_(comics)",
      revision_id: 123457, continuity: "marvel_comics", section: "Lead", license: "CC BY-SA 4.0",
      license_url: "https://creativecommons.org/licenses/by-sa/4.0/", attribution: "Wikipedia contributors",
      attribution_url: "https://en.wikipedia.org/wiki/Mjolnir_(comics)?action=history",
    },
  ],
};

function turn(id: string, question: string, text: string, metadata: AssistantResponse, position = 1): Message[] {
  const created_at = "2026-12-12T00:00:00Z";
  return [
    { id: `${id}-user`, role: "user", text: question, position, created_at, status: null },
    { id: `${id}-assistant`, role: "assistant", text, position: position + 1, created_at, status: metadata.status, response: metadata },
  ];
}

async function stubApi(page: Page, v2 = false) {
  let conversations = structuredClone<Conversation[]>(threads);
  if (v2) conversations.push({
    id: "v2-greeting", title: "Greeting", created_at: "2026-12-09T00:00:00Z", revision: 1,
  });
  const transcripts = new Map<string, Message[]>([
    ["thor", turn("thor", "What is Thor’s hammer called in Marvel Comics?", "In Marvel Comics, Thor wields the enchanted hammer Mjolnir. The sources identify the hammer by name.", answer)],
    ["scarlet", turn("scarlet", "Who is Scarlet Witch in both continuities?", "The available sources identify Wanda Maximoff as Scarlet Witch.", {
      ...answer, status: "partial", citations: [], claims: [], continuity: null,
      unanswered: ["The available sources do not establish every difference between the two versions."],
    })],
    ["v2-greeting", turn("v2-greeting", "hi", "Hello! What would you like to explore?", {
      ...answer, status: "clarification_needed", abstained: true, continuity: null,
      citations: [], claims: [], v2: { provider: "cloudflare", retrieval_unavailable: false,
        followups: [], segments: [{ text: "Hello! What would you like to explore?", basis: "conversation", refs: [], continuity: null }] },
    })],
    ["doom", turn("doom", "Which Earth does Doctor Doom come from?", "The retrieved sources don’t establish the requested universe.", {
      ...answer, status: "insufficient", citations: [], claims: [], continuity: null, abstained: true,
    })],
  ]);
  const chat: { message: string; continuity: string | null; qualify_model?: boolean }[] = [];
  let flashLiteQualified = false;
  const pagination = (total: number) => ({ total, limit: 50, offset: 0, next_offset: null });
  await page.route("**/api/v1/**", async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    if (path === "/api/v1/capabilities" && v2) {
      await route.fulfill({ json: {
        engine: "v2",
        providers: [
          { id: "groq", available: true, qualification: "primary", cooldown_seconds: 0 },
          { id: "cloudflare", available: true, qualification: "manual_preview", cooldown_seconds: 0 },
          { id: "sambanova", available: true, qualification: "qualified", cooldown_seconds: 0 },
          { id: "inferbase", available: false, qualification: "blocked", cooldown_seconds: 0, reason: "Free route unverified." },
          { id: "gemini", model: "gemini-3.8-flash", available: true, qualification: "qualified", cooldown_seconds: 0,
            models: [
              { id: "gemini-3.8-flash", available: true, availability_state: "ready", reason: "" },
              { id: "gemini-3.6-flash", available: true, availability_state: "ready", reason: "" },
              { id: "gemini-3.1-flash-lite", label: "Gemini 3.1 Flash-Lite", available: true,
                standalone_verified: true, application_qualified: flashLiteQualified,
                availability_state: flashLiteQualified ? "ready" : "qualification_pending", reason: "" },
            ],
          },
        ],
      } });
      return;
    }
    if (path === "/api/v1/chat") {
      const payload = request.postDataJSON();
      chat.push(payload);
      if (payload.qualify_model && payload.model === "gemini-3.1-flash-lite") flashLiteQualified = true;
      if (payload.message.includes("quota")) {
        await route.fulfill({ status: 429, json: { error: { code: "provider_rate_limit", message: "Quota exhausted" } } });
        return;
      }
      const conversation = conversations.find(row => row.id === payload.conversation_id)!;
      const answers = transcripts.get(conversation.id) ?? [];
      const metadata: AssistantResponse = payload.message === "Who is he?" ? {
        ...answer, status: "clarification_needed", abstained: true, continuity: null,
        clarification: "Which character are you referring to?", claims: [], citations: [],
      } : { ...answer };
      const text = metadata.clarification ?? "Thor wields a hammer called Mjolnir.";
      if (v2) metadata.v2 = {
        provider: payload.provider,
        retrieval_unavailable: false,
        followups: ["Compare the adaptations"],
        segments: [
          { text, basis: "sourced", refs: ["E1"], continuity: "marvel_comics" },
          { text: "**General knowledge:**\n\n### Symbolism\n\n- **Worthiness**\n- Responsibility", basis: "general", refs: [], continuity: null },
          { text: "What the hammer represents changes with the story.", basis: "general", refs: [], continuity: null },
        ],
      };
      const [user, assistant] = turn(`${conversation.id}-${answers.length}`, payload.message, text, metadata, answers.length + 1);
      transcripts.set(conversation.id, [...answers, user, assistant]);
      conversation.revision += 1;
      conversation.title ??= payload.message.trim().replace(/\s+/g, " ").slice(0, 80);
      await route.fulfill({ json: { ...metadata, answer: text, user_message_id: user.id, assistant_message_id: assistant.id } });
      return;
    }
    if (path === "/api/v1/conversations") {
      if (method === "POST") {
        const created = { id: "new-chat", title: null, created_at: "2026-12-12T00:00:00Z", revision: 0 };
        conversations = [created, ...conversations];
        await route.fulfill({ status: 201, json: created });
      } else {
        await route.fulfill({ json: { conversations, pagination: pagination(conversations.length) } });
      }
      return;
    }
    const id = path.split("/").at(-1);
    const conversation = conversations.find(row => row.id === id);
    if (!conversation) {
      await route.fulfill({ status: 404, json: { error: { code: "conversation_not_found", message: "Missing conversation" } } });
      return;
    }
    if (method === "DELETE") {
      conversations = conversations.filter(row => row.id !== id);
      await route.fulfill({ status: 204 });
    } else if (method === "PATCH") {
      conversation.title = request.postDataJSON().title;
      await route.fulfill({ json: conversation });
    } else {
      const messages = transcripts.get(conversation.id) ?? [];
      await route.fulfill({ json: { conversation, messages, pagination: pagination(messages.length) } });
    }
  });
  return chat;
}

test("V2 persists segments and selects a provider explicitly", async ({ page }) => {
  const requests = await stubApi(page, true);
  await page.goto("/");
  await page.getByLabel("Answer provider").selectOption("cloudflare");
  await page.getByLabel("Ask a Marvel question").fill("Tell me about Thor");
  await page.getByRole("button", { name: "Ask HERBIE" }).click();
  await expect(page.getByText("General knowledge · unverified")).toHaveCount(0);
  const turn = page.getByRole("article", { name: "H.E.R.B.I.E. response" });
  await expect(turn.getByRole("heading", { name: "Symbolism" })).toBeVisible();
  await expect(turn.getByRole("listitem").filter({ hasText: "Worthiness" })).toBeVisible();
  await expect(turn.getByText("General knowledge:", { exact: true })).toHaveCount(0);
  expect(requests[0]).toMatchObject({ provider: "cloudflare" });
  await page.reload();
  await expect(page.getByLabel("Answer provider")).toHaveValue("cloudflare");
  await expect(page.getByText("General knowledge · unverified")).toHaveCount(0);
  await page.getByRole("button", { name: "Inspect source 1", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
  await page.getByRole("button", { name: "Close sources", exact: true }).click();
  const response = page.waitForResponse(res =>
    res.request().method() === "POST" && res.url().endsWith("/api/v1/chat")
  );
  await page.getByRole("button", { name: "Compare the adaptations" }).click();
  expect((await response).ok()).toBe(true);
  expect(requests).toHaveLength(2);
  expect(requests[1]).toMatchObject({ message: "Compare the adaptations", provider: "cloudflare", conversation_id: requests[0].conversation_id });
});

test("switches qualified providers without replacing the conversation", async ({ page }) => {
  const requests = await stubApi(page, true);
  await page.goto("/");
  const provider = page.getByLabel("Answer provider");
  const composer = page.getByLabel("Ask a Marvel question");
  await expect(provider.locator('option[value="inferbase"]')).toHaveCount(0);
  await provider.selectOption("cloudflare");
  await composer.fill("Tell me about Thor");
  await page.getByRole("button", { name: "Ask HERBIE" }).click();
  await expect(page.getByRole("article", { name: "H.E.R.B.I.E. response" })).toHaveCount(1);
  const conversation = new URL(page.url()).searchParams.get("conversation");
  await provider.selectOption("gemini|gemini-3.6-flash");
  await composer.fill("What about his hammer?");
  await page.getByRole("button", { name: "Ask HERBIE" }).click();
  await expect(page.getByRole("article", { name: "H.E.R.B.I.E. response" })).toHaveCount(2);
  expect(requests[1]).toMatchObject({ provider: "gemini", model: "gemini-3.6-flash", conversation_id: conversation });
  await page.reload();
  await expect(provider).toHaveValue("gemini|gemini-3.6-flash");
});

test("a legacy V2 greeting with no disambiguation choices has no clarification badge", async ({ page }) => {
  await stubApi(page, true);
  await page.goto("/?conversation=v2-greeting");
  await expect(page.getByText("Hello! What would you like to explore?")).toBeVisible();
  await expect(page.getByText("Clarification needed")).toHaveCount(0);
});

async function capture(page: Page, file: string) {
  const output = process.env.HERBIE_SCREENSHOT_DIR;
  if (!output) return;
  await mkdir(output, { recursive: true });
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: join(output, file), animations: "disabled" });
}

async function checkThemeContrast(page: Page) {
  const ratios = await page.evaluate(() => {
    const styles = getComputedStyle(document.documentElement);
    const lightness = (token: string) => {
      const hex = styles.getPropertyValue(token).trim().slice(1);
      const channels = hex.length === 3 ? [...hex].map(value => value.repeat(2)) : hex.match(/../g)!;
      const linear = channels.map(value => parseInt(value, 16) / 255)
        .map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
      return linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722;
    };
    const pairs = [
      ["--ink", "--surface"], ["--muted", "--raised"], ["--primary", "--on-primary"],
      ["--on-selected", "--selected"], ["--caution", "--caution-surface"], ["--error", "--error-surface"],
    ];
    return pairs.map(tokens => {
      const values = tokens.map(lightness);
      return (Math.max(...values) + 0.05) / (Math.min(...values) + 0.05);
    });
  });
  ratios.forEach(ratio => expect(ratio).toBeGreaterThanOrEqual(4.5));
}

for (const theme of ["dark", "light"] as const) {
  test(`desktop ${theme} workspace and source inspection`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: theme });
    await page.addInitScript(value => localStorage.setItem("herbie-theme", value), theme);
    await stubApi(page);
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Every universe has a story." })).toBeVisible();
    await expect(page.getByRole("button", { name: "Thor and Mjolnir" })).toBeEnabled();
    expect(await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)).toBe(theme);
    await checkThemeContrast(page);
    await capture(page, `desktop-${theme}-welcome.png`);
    await page.getByRole("button", { name: "Thor and Mjolnir" }).click();
    await page.getByRole("button", { name: "Sources", exact: true }).click();
    await expect(page.getByRole("complementary", { name: "Sources" })).toBeVisible();
    await expect(page.getByText("Linked claims")).toHaveCount(2);
    await expect(page.getByRole("link", { name: "Open Wikipedia source" }).first()).toHaveAttribute("href", /wikipedia\.org/);
    await capture(page, `desktop-${theme}-sources.png`);
  });

  test(`mobile ${theme} history, transcript and citation sheet`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: theme });
    await page.addInitScript(value => localStorage.setItem("herbie-theme", value), theme);
    await stubApi(page);
    await page.goto("/");
    await page.getByRole("button", { name: "Open conversation history" }).click();
    const drawer = page.getByRole("dialog", { name: "H.E.R.B.I.E." });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByRole("button", { name: "Thor and Mjolnir" })).toBeEnabled();
    if (theme === "dark") await capture(page, "mobile-dark-history.png");
    await drawer.getByRole("button", { name: "Thor and Mjolnir" }).click();
    await expect(page.getByText("In Marvel Comics, Thor wields", { exact: false })).toBeVisible();
    await capture(page, `mobile-${theme}-conversation.png`);
    await page.getByRole("button", { name: "Sources", exact: true }).click();
    const sheet = page.getByRole("dialog", { name: "Sources" });
    await expect(sheet.getByText("Wikipedia contributors").first()).toBeVisible();
    await capture(page, `mobile-${theme}-sources.png`);
    await page.keyboard.press("Escape");
    await expect(sheet).toBeHidden();
    await expect(page.getByRole("button", { name: "Sources", exact: true })).toBeFocused();
    await page.setViewportSize({ width: 320, height: 640 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  });
}

test("creates a chat, restores citations and persists a manual title", async ({ page }) => {
  const calls = await stubApi(page);
  await page.goto("/");
  const starter = page.getByRole("region", { name: "Conversation" }).locator("[aria-label='Suggested requests'] button").first();
  const prompt = (await starter.innerText()).trim();
  await starter.click();
  await expect(page.getByRole("heading", { name: prompt.slice(0, 80) })).toBeVisible();
  const history = page.getByRole("navigation", { name: "Saved conversations" });
  await history.getByRole("button", { name: "Scarlet Witch across continuities" }).click({button:"right"});
  await page.getByRole("menuitem", { name: "Rename conversation" }).click();
  await page.getByLabel("Title", { exact: true }).fill("Asgard");
  await page.getByRole("button", { name: "Save title" }).click();
  await expect(page.getByRole("heading", { name: prompt.slice(0, 80) })).toBeVisible();
  await expect(history.getByRole("button", { name: "Asgard", exact: true })).toBeVisible();
  await history.getByRole("button", { name: "Asgard", exact: true }).click();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Asgard" })).toBeVisible();
  expect(calls).toHaveLength(1);
  expect(calls[0].continuity).toBeNull();
  await history.getByRole("button", { name: "Asgard", exact: true }).press("Shift+F10");
  await page.getByRole("menuitem", { name: "Delete conversation" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Marvel Intelligence" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Asgard" })).toBeHidden();
});

test("shows clarification, partial coverage, abstention and a quota error without retry", async ({ page }) => {
  const calls = await stubApi(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Scarlet Witch across continuities" }).click();
  await expect(page.getByText("Partial coverage")).toHaveCount(0);
  await expect(page.getByText("Still unanswered")).toBeVisible();
  await page.getByRole("button", { name: "Doctor Doom in Earth-616" }).click();
  await expect(page.getByText("Insufficient evidence")).toHaveCount(0);
  await page.getByRole("button", { name: "New Chat" }).click();
  await page.getByRole("textbox", { name: "Ask a Marvel question" }).fill("Who is he?");
  await page.getByRole("textbox", { name: "Ask a Marvel question" }).press("Enter");
  await expect(page.getByText("Clarification needed")).toHaveCount(0);
  await expect(page.getByText("Which character are you referring to?")).toBeVisible();
  await page.getByRole("textbox", { name: "Ask a Marvel question" }).fill("quota example");
  await page.getByRole("button", { name: "Ask HERBIE" }).click();
  await expect(page.getByRole("alert")).toContainText("quota or rate limit");
  await expect(page.getByRole("textbox", { name: "Ask a Marvel question" })).toHaveValue("");
  await expect(page.getByText("quota example", { exact: true })).toBeVisible();
  expect(calls).toHaveLength(2);
  await page.reload();
  await expect(page.getByText("quota example", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Retry message" }).click();
  await expect.poll(() => calls.length).toBe(3);
});

test("theme preference persists and system follows browser preference", async ({ page }) => {
  await stubApi(page);
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByRole("button", { name: "Dark theme" }).click();
  await page.reload();
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(page.getByRole("button", { name: "Dark theme" })).toHaveAttribute("aria-pressed", "true");
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)).toBe("dark");
  await page.getByRole("button", { name: "System theme" }).click();
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)).toBe("light");
});


test("pending routes require explicit model testing and then enter their provider group", async ({ page }) => {
  const calls = await stubApi(page, true);
  await page.goto("/");
  const provider = page.getByLabel("Answer provider");
  await expect(provider.locator('option[value="gemini|gemini-3.1-flash-lite"]')).toHaveCount(0);
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByRole("button", { name: "Model settings" }).click();
  const trial = page.getByRole("dialog", { name: "Model settings" });
  await expect(trial.getByText("Gemini 3.1 Flash-Lite")).toBeVisible();
  await trial.getByRole("button", { name: "Test", exact: true }).click();
  const input = page.getByRole("textbox", { name: "Ask a Marvel question" });
  await input.fill("What is Thor's hammer called?");
  await input.press("Enter");
  await expect(page.getByRole("article")).toBeVisible();
  expect(calls[0]?.qualify_model).toBe(true);
  await expect(provider.locator('optgroup[label="Google Gemini"] option[value="gemini|gemini-3.1-flash-lite"]')).toHaveCount(1);
  await input.fill("Who can wield it?");
  await input.press("Enter");
  await expect.poll(() => calls.length).toBe(2);
  expect(calls[1]?.qualify_model).toBeUndefined();
});
