// The assistant panel in a real browser. The server has no Anthropic key in tests, so the first test checks the
// switched-off message, and the second replays a scripted reply in place of the API to check the UI.
import { expect, test } from "@playwright/test";

async function openSample(page: import("@playwright/test").Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Calibration cube" }).click();
  await page.getByRole("button", { name: "Skip for now" }).click();
}

test("the panel matches whether the server has a key", async ({ page, request }) => {
  const { assistant } = await (await request.get("/api/health")).json();
  await openSample(page);
  const box = page.getByRole("textbox", { name: "Message to the assistant" });
  if (assistant) {
    await expect(box).toBeVisible();
  } else {
    await expect(page.getByText("The assistant is switched off on this server.")).toBeVisible();
    await expect(box).toHaveCount(0);
  }
  await expect(page.getByRole("button", { name: "Slice and estimate" })).toBeEnabled(); // the rest still works
});

test("a scripted reply streams in, shows what changed, and reloads the part", async ({ page }) => {
  await openSample(page);
  const jobId = await page.evaluate(async () => {
    const token = localStorage.getItem("printready.token");
    const jobs = await (await fetch("/api/jobs", { headers: { Authorization: `Bearer ${token}` } })).json();
    return jobs[0].job_id as string;
  });
  // Change the part for real, as the assistant's tool would, so the reload has something to show.
  await page.route(`**/api/jobs/${jobId}/chat`, async (route) => {
    if (route.request().method() === "GET") {
      return route.fulfill({ json: { entries: [], enabled: true } });
    }
    const token = await page.evaluate(() => localStorage.getItem("printready.token"));
    const job = await (await page.request.get(`/api/jobs/${jobId}`, { headers: { Authorization: `Bearer ${token}` } })).json();
    await page.request.patch(`/api/jobs/${jobId}/settings`, {
      headers: { Authorization: `Bearer ${token}` }, data: { version: job.version, changes: { walls: 4 } },
    });
    const sse = (e: object) => `event: x\ndata: ${JSON.stringify(e)}\n\n`;
    return route.fulfill({
      status: 200, headers: { "Content-Type": "text/event-stream" },
      body: sse({ type: "text", text: "I'll add walls, since **walls** carry most of the load." }) +
        sse({ type: "tool_start", name: "update_settings" }) +
        sse({ type: "tool_done", name: "update_settings", summary: "Changed walls to 4", is_error: false }) +
        sse({ type: "text", text: "\n\nDone." }) + sse({ type: "done", changed: true, reload: true }),
    });
  });
  await page.reload();
  await page.getByRole("button", { name: /Calibration cube|01 calibration cube/ }).first().click();
  await page.getByRole("button", { name: "It holds a shelf. Make it strong enough." }).click();
  await expect(page.getByText("Changed walls to 4")).toBeVisible();
  await expect(page.locator(".chat-msg.assistant strong", { hasText: "walls" })).toBeVisible();
  await expect(page.getByText("Done.")).toBeVisible();
  await expect(page.getByLabel("Walls", { exact: true })).toHaveValue("4"); // the part was reloaded after the change
  await page.screenshot({ path: "e2e/screens/assistant.png" });
});
