import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

test("renders a persisted visual reference from live discovery metadata", async ({ page }) => {
  const fixture = process.env.HERBIE_VISUAL_REPLAY;
  test.skip(!fixture, "Supply a captured local chat replay with actual search metadata");
  const saved = JSON.parse(await readFile(fixture!, "utf8"));
  const image = saved.messages.at(-1).response.v2.illustrations[0];
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/capabilities") return route.fulfill({ json: { engine: "v1", providers: [] } });
    const pagination = { total: 2, limit: 50, offset: 0, next_offset: null };
    if (path.endsWith(saved.conversation.id)) return route.fulfill({ json: { ...saved, pagination } });
    return route.fulfill({ json: { conversations: [saved.conversation], pagination } });
  });
  await page.goto("/?conversation=" + saved.conversation.id);
  const article = page.getByRole("article");
  await expect(article.getByRole("link", { name: "Open visual reference" }))
    .toHaveAttribute("href", image.source_url);
  await expect(article.getByText(image.caption)).toBeVisible();
  await expect(article.locator("figure img")).toHaveCount(0);
});
