// End-to-end smoke test (spec 05): the whole path a first-time visitor takes, in a real browser.
import { expect, test, type Page } from "@playwright/test";

const SHOTS = "e2e/screens";

async function shot(page: Page, name: string) {
  await page.waitForTimeout(400); // let the 3D view draw
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

test("upload, intake, risks, orientation, slice, preview, download", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error") problems.push(`console: ${m.text()}`); });

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Will it print?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Overhang wedge" })).toBeVisible();
  await shot(page, "01-empty");

  // A sample, then the intake questions.
  await page.getByRole("button", { name: "Overhang wedge" }).click();
  await expect(page.getByRole("heading", { name: "What is this part for?" })).toBeVisible();
  await expect(page.locator("canvas")).toBeVisible();
  await shot(page, "02-intake");
  await page.getByLabel(/Carries weight/).check();
  await page.getByRole("button", { name: "Recommend settings" }).click();
  await expect(page.getByText("Recommended, with reasons")).toBeVisible();
  await expect(page.getByLabel("Infill", { exact: true })).toHaveValue("40");

  // The overhang risk, selected and explained. The recommended supports now hold it up, so it is a note.
  const overhang = page.getByRole("button", { name: /Overhang held up by supports/ }).first();
  await expect(overhang).toBeVisible();
  await overhang.click();
  await expect(page.getByText(/What to do:/).first()).toBeVisible();
  await shot(page, "03-risk-selected");
  await page.keyboard.press("Escape");

  // Best orientation: needs no support, so the overhang risk goes away.
  await page.getByRole("button", { name: /Which way up/ }).click();
  await page.getByRole("button", { name: "Find the best way up" }).click();
  await expect(page.getByText(/Needs no support/).first()).toBeVisible();
  await page.getByRole("button", { name: "Use this way up" }).first().click();
  await expect(page.getByRole("button", { name: /Overhang/ })).toHaveCount(0);
  await expect(page.getByText(/The reasons below are out of date/)).toBeVisible();
  await shot(page, "04-turned");

  // Slice, then the print preview with its layer slider and legend.
  await page.getByRole("button", { name: "Slice and estimate" }).click();
  await expect(page.getByText("Print time")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText(/PrusaSlicer's estimate/)).toBeVisible();
  await page.getByRole("button", { name: "Show print preview" }).click();
  const slider = page.getByRole("slider");
  await expect(slider).toBeVisible();
  await expect(page.getByText("What the printer lays down")).toBeVisible();
  await shot(page, "05-preview-top");
  await slider.fill("10");
  await expect(page.getByText(/^Layer 11 of/)).toBeVisible();
  await page.getByRole("checkbox", { name: /Infill/ }).first().uncheck();
  await shot(page, "06-preview-layer-11");

  // The G-code downloads with the part's name.
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Download G-code" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/\.gcode$/);

  // The part is in the list, and a changed setting marks the estimate out of date.
  await expect(page.getByRole("navigation", { name: "My parts" }).getByText("02 overhang wedge")).toBeVisible();
  await page.getByLabel("Walls", { exact: true }).selectOption("5");
  await expect(page.getByText(/These numbers are out of date/)).toBeVisible();
  await shot(page, "07-stale-estimate");

  // Undo takes the change back, and the estimate is current again.
  await page.getByRole("button", { name: "Undo: walls 5" }).click();
  await expect(page.getByLabel("Walls", { exact: true })).toHaveValue("4");
  await expect(page.getByText(/These numbers are out of date/)).toHaveCount(0);
  await page.locator("body").click({ position: { x: 5, y: 5 } });
  await page.keyboard.press("Control+z"); // the turn before that, from the keyboard
  await expect(page.getByRole("button", { name: /^Undo: recommended settings|^Undo: what the part is for/ })).toBeVisible();

  // The material saver: find savings, use them, then undo.
  await page.getByRole("button", { name: /Use less plastic/ }).click();
  await page.getByRole("button", { name: "Find savings" }).click();
  await expect(page.getByText("Plastic saved")).toBeVisible({ timeout: 60_000 });
  await shot(page, "08-saver");
  await page.getByRole("button", { name: "Use these settings" }).click();
  await expect(page.getByRole("button", { name: "Undo: the material saver" })).toBeVisible();
  await page.getByRole("button", { name: "Undo: the material saver" }).click();
  await expect(page.getByLabel("Walls", { exact: true })).toHaveValue("4");


  // The cut tool: cut the too-big sample in half so it fits, then undo.
  await page.getByRole("button", { name: "+ New part" }).click();
  await page.getByRole("button", { name: "Too big" }).click();
  await page.getByRole("button", { name: "Skip for now" }).click();
  await expect(page.getByRole("button", { name: /Too big for the printer/ })).toBeVisible();
  await page.getByRole("button", { name: "✂ Cut" }).click();
  await page.getByLabel("Across the width").check();
  await expect(page.getByText(/150.0 mm from the left, 150.0 mm from the right/)).toBeVisible();
  await shot(page, "09-cut-plane");
  await page.getByRole("button", { name: "Keep the left" }).click();
  await expect(page.getByRole("button", { name: /Too big for the printer/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Undo: cutting off the right" })).toBeVisible();
  await expect(page.getByText(/75.0 mm from the left, 75.0 mm from the right/)).toBeVisible(); // re-centred
  await shot(page, "10-cut-done");
  await page.getByRole("button", { name: "Undo: cutting off the right" }).click();
  await expect(page.getByRole("button", { name: /Too big for the printer/ })).toBeVisible();

  expect(problems, problems.join("\n")).toEqual([]);
});
