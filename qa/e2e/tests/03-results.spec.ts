import { readFileSync } from "node:fs";
import { test, expect, visit } from "../lib/fixtures";
import type { Page } from "@playwright/test";

// One term's results, end to end: unpublish, correct a mark, recompute,
// publish, and check what the parent sees at each stage.
test.describe.configure({ mode: "serial" });
const ada = String(60 + (Math.floor(Date.now() / 60_000) % 35)); // a new mark each run

async function openResults(page: Page) {
  await visit(page, "/admin/results");
  await page.getByLabel("Class level").selectOption({ label: "JSS1" });
  await page.getByLabel("Arm").selectOption({ label: "A" });
  await expect(page.getByRole("button", { name: /^(Publish|Unpublish)/ }).first()).toBeVisible();
}

test("admin unpublishes the class", async ({ as }) => {
  const page = await as("admin");
  await openResults(page);
  const un = page.getByRole("button", { name: /^Unpublish/ });
  if (await un.isEnabled().catch(() => false)) {
    await un.click();
    await page.getByRole("dialog").getByRole("button", { name: "Unpublish" }).click();
    await expect(page.getByText(/Unpublished \d+ result/)).toBeVisible();
  }
});

test("parent no longer sees the results", async ({ as }) => {
  const page = await as("parent");
  await visit(page, "/parent/results");
  await expect(page.locator("main")).not.toContainText("Position in class");
  await expect(page.getByRole("button", { name: "Download report card" }).and(page.locator(":enabled"))).toHaveCount(0);
});

test("teacher can't submit a mark over the maximum", async ({ as }) => {
  const page = await as("teacher");
  await visit(page, "/teacher/marks");
  const cell = page.getByRole("textbox", { name: "Okafor, Ada CA1" });
  for (const bad of ["101", "-5", "abc"]) {
    await cell.fill(bad);
    await expect(page.getByText(/Fix 1 cell in red/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Submit scores" })).toBeDisabled();
  }
});

test("teacher corrects a mark and it is still there after a reload", async ({ as }) => {
  const page = await as("teacher");
  await visit(page, "/teacher/marks");
  const cell = page.getByRole("textbox", { name: "Okafor, Ada CA1" });
  await cell.fill(ada);
  await page.getByRole("button", { name: "Submit scores" }).click();
  await expect(page.getByText("Scores saved.")).toBeVisible();
  await visit(page, "/teacher/marks");
  await expect(cell).toHaveValue(`${ada}.00`);
});

test("teacher writes a remark", async ({ as }) => {
  const page = await as("teacher");
  await visit(page, "/teacher/remarks");
  await page.getByRole("textbox", { name: "Remark for Okafor Ada" }).fill(`Steady work this term (${ada}).`);
  await page.getByRole("button", { name: /^Save \d+ remark/ }).click();
  await expect(page.getByText(/\d+ remarks? saved/)).toBeVisible();
  await visit(page, "/teacher/remarks");
  await expect(page.getByRole("textbox", { name: "Remark for Okafor Ada" })).toHaveValue(`Steady work this term (${ada}).`);
});

test("admin recomputes and publishes", async ({ as }) => {
  const page = await as("admin");
  await openResults(page);
  await page.getByRole("button", { name: /^(Recompute|Compute)/ }).click();
  await expect(page.getByText(/Results recomputed/)).toBeVisible();
  await page.getByRole("button", { name: /^Publish/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Publish anyway" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("button", { name: /^Unpublish/ })).toBeEnabled();
});

test("parent sees the new mark and downloads the report card", async ({ as }) => {
  const page = await as("parent");
  await visit(page, "/parent/results");
  await expect(page.getByRole("row", { name: /^Mathematics/ })).toContainText(`${ada}.00`);
  const download = page.waitForEvent("download", { timeout: 45_000 });
  await page.getByRole("button", { name: "Download report card" }).click();
  const file = readFileSync(await (await download).path());
  expect(file.subarray(0, 4).toString()).toBe("%PDF");
});

test("marks are locked again for the teacher", async ({ as }) => {
  const page = await as("teacher");
  await visit(page, "/teacher/marks");
  await expect(page.getByText("Marks are locked.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Submit scores" })).toHaveCount(0);
});
