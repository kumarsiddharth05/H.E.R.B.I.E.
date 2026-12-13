import { readFile, mkdir } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { expect, test } from "@playwright/test";

const replayPath = process.env.HERBIE_FRAMEWORK_REPLAY;
const screenshots = process.env.HERBIE_FRAMEWORK_SCREENSHOTS;
test.skip(!replayPath, "Use the serialized response from the actual mocked FastAPI chat endpoint");

test("renders persisted framework compositions from the chat API", async ({ page }) => {
  const responses = JSON.parse(await readFile(replayPath!, "utf8")) as Record<string, unknown>[];
  let conversations: Record<string, unknown>[] = [];
  let saved: Record<string, unknown>[] = [];
  let nextConversation = 0;
  let nextResponse = 0;
  const now = "2026-12-13T12:00:00Z";
  await page.route("**/api/v1/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path === "/api/v1/capabilities") {
      await route.fulfill({ json: { engine: "v2", providers: [
        { id: "groq", model: "openai/gpt-oss-120b", available: true, qualification: "primary", cooldown_seconds: 0,
          models: [{ id: "openai/gpt-oss-120b", available: true, availability_state: "ready", reason: "" }] },
      ] } });
      return;
    }
    if (path === "/api/v1/conversations" && request.method() === "GET") {
      await route.fulfill({ json: { conversations, pagination: { total: conversations.length, limit: 24, offset: 0, next_offset: null } } });
      return;
    }
    if (path === "/api/v1/conversations" && request.method() === "POST") {
      nextConversation += 1;
      const conversation = { id: `framework-${nextConversation}`, title: null, created_at: now, revision: 0 };
      conversations = [conversation, ...conversations];
      saved = [];
      await route.fulfill({ status: 201, json: conversation });
      return;
    }
    if (path === "/api/v1/chat/progress/" + path.split("/").at(-1)) {
      await route.fulfill({ json: { phase: "compose", preview: "" } });
      return;
    }
    if (path === "/api/v1/chat") {
      const payload = responses[nextResponse++];
      if (!payload) {
        await route.fulfill({ status: 500, json: { error: { code: "missing_replay" } } });
        return;
      }
      const answer = String(payload.answer);
      const userId = String(payload.user_message_id);
      const assistantId = String(payload.assistant_message_id);
      saved = [
        ...saved,
        { id: userId, role: "user", text: String(request.postDataJSON().message), position: saved.length + 1, created_at: now, status: null },
        { id: assistantId, role: "assistant", text: answer, position: saved.length + 2, created_at: now, status: String(payload.status), response: payload },
      ];
      await route.fulfill({ json: payload });
      return;
    }
    const conversationId = path.split("/").at(-1)!;
    const conversation = conversations.find(item => item.id === conversationId);
    if (conversation) {
      if (request.method() === "GET") {
        await route.fulfill({ json: { conversation, messages: saved, pagination: { total: saved.length, limit: 50, offset: 0, next_offset: null } } });
        return;
      }
    }
    await route.fulfill({ status: 404, json: { error: { code: "not_found", message: "Not found" } } });
  });

  await page.goto("/");
  const composer = page.getByRole("textbox", { name: "Ask a Marvel question" });
  await composer.fill("Compare Venom, Carnage and Toxin");
  await composer.press("Enter");
  await expect(page.getByText("Venom", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Carnage", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Toxin", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Sourced relationships" })).toContainText("Venom");
  await expect(page.getByRole("region", { name: "Sourced relationships" })).toContainText("Toxin");
  if (screenshots) {
    const path = resolve(screenshots, "framework-symbiote.png");
    await mkdir(dirname(path), { recursive: true });
    await page.screenshot({ path, fullPage: true });
  }

  await page.getByRole("button", { name: "New Chat" }).click();
  await composer.fill("Who created Deadpool?");
  await composer.press("Enter");
  await expect(page.getByText("Deadpool", { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/Rob Liefeld/).first()).toBeVisible();
  if (screenshots) {
    const path = resolve(screenshots, "framework-factual.png");
    await mkdir(dirname(path), { recursive: true });
    await page.screenshot({ path, fullPage: true });
  }
});
