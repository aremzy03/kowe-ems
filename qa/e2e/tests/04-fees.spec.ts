import { readFileSync } from "node:fs";
import { test, expect, visit, ids } from "../lib/fixtures";
import type { Page } from "@playwright/test";

// A cash payment, end to end: record, receipt, parent's balance, reversal.
// The balance finishes where it started.
const invoice = ids.invoices[0]; // Ada Okafor
const ref = `E2E-${Date.now()}`;
let before = 0;
let receipt = "";

const naira = (s: string) => Number(s.replace(/[^\d.]/g, ""));
async function balance(page: Page, base: string) {
  await visit(page, `${base}/invoices/${invoice}`);
  const p = page.locator("p", { hasText: /^Balance$/ }).locator("xpath=following-sibling::p[1]");
  await expect(p).toBeVisible();
  return naira(await p.innerText());
}

test.describe("one cash payment", () => {
test.describe.configure({ mode: "serial" });

test("bursar records a cash payment from the invoice", async ({ as }) => {
  const page = await as("bursar");
  before = await balance(page, "/bursar");
  await page.getByRole("link", { name: "Record payment" }).click();
  await expect(page.getByLabel("Amount")).not.toHaveValue("");
  await page.getByLabel("Amount").fill("2,500");
  await page.getByLabel("Reference").fill(ref);
  await page.getByRole("button", { name: "Record payment" }).click();
  await expect(page.getByText(/Payment recorded/)).toContainText("2,500");
  receipt = (await page.getByText(/RCT-\d{4}-\d+/).first().innerText()).match(/RCT-\d{4}-\d+/)![0];
  const download = page.waitForEvent("download", { timeout: 45_000 });
  await page.getByRole("button", { name: /Download receipt/ }).click();
  expect(readFileSync(await (await download).path()).subarray(0, 4).toString()).toBe("%PDF");
  expect(await balance(page, "/bursar")).toBe(before - 2500);
});

test("parent sees the lower balance and the receipt", async ({ as }) => {
  const page = await as("parent");
  await visit(page, "/parent/fees");
  await expect(page.locator("main")).toContainText((before - 2500).toLocaleString("en-NG"));
  await expect(page.getByRole("button", { name: `Download receipt ${receipt}` })).toBeVisible();
});

test("bursar asks for a reversal; the money still counts as paid", async ({ as }) => {
  const page = await as("bursar");
  await visit(page, "/bursar/payments");
  const row = page.getByRole("row", { name: new RegExp(receipt) });
  await row.getByRole("button", { name: "Request reversal" }).click();
  await page.getByLabel("Reason").fill("E2E test payment");
  await page.getByRole("button", { name: "Send request" }).click();
  await expect(page.getByRole("heading", { name: "Your reversal requests" })).toBeVisible();
  expect(await balance(page, "/bursar")).toBe(before - 2500);
});

test("admin approves it and the balance goes back up", async ({ as }) => {
  const page = await as("admin");
  await visit(page, "/admin/finance/payments");
  await page.locator("#reversal-requests li", { hasText: receipt }).getByRole("button", { name: "Reverse" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Reverse receipt" }).click();
  await expect(page.getByRole("row", { name: new RegExp(receipt) })).toContainText("Reversed");
  expect(await balance(page, "/admin/finance")).toBe(before);
});

test("the finance log has the payment and its reversal", async ({ as }) => {
  const page = await as("admin");
  await visit(page, "/admin/finance/audit");
  await expect(page.locator("main")).toContainText(/revers/i);
  await expect(page.locator("main")).toContainText(receipt);
});

test("bad amounts are refused", async ({ as }) => {
  const page = await as("bursar");
  for (const bad of ["0", "-50", "abc"]) {
    await visit(page, `/bursar/payments/manual?invoice=${invoice}`);
    await expect(page.getByLabel("Amount")).not.toHaveValue("");
    await page.getByLabel("Amount").fill(bad);
    await page.getByRole("button", { name: "Record payment" }).click();
    await expect(page.locator("main p.text-danger")).toBeVisible();
    await expect(page.getByText(/Payment recorded/)).toHaveCount(0);
  }
  expect(await balance(page, "/bursar")).toBe(before);
});

});

for (const role of ["admin", "bursar"] as const)
  test(`${role} can find a student by name on Manual payment`, async ({ as }) => {
    const page = await as(role);
    await visit(page, role === "admin" ? "/admin/finance/payments/manual" : "/bursar/payments/manual");
    await page.getByRole("combobox", { name: "Student" }).fill("Ada Okafor");
    await page.getByRole("option", { name: /Okafor/ }).first().click();
    await expect(page.getByLabel("Invoice")).toBeEnabled();
    await page.getByLabel("Invoice").selectOption({ index: 1 });
    await expect(page.getByLabel("Amount")).toHaveValue(/^\d+\.\d\d$/);
    await expect(page.getByRole("button", { name: "Record payment" })).toBeEnabled();
  });

test("parent is told clearly when online payment isn't available", async ({ as }) => {
  // qa2 has no approved bank account, so checkout must fail politely.
  const page = await as("parent");
  await visit(page, `/parent/fees/pay?invoice=${invoice}`);
  const pay = page.getByRole("button", { name: /pay/i }).first();
  await expect(pay).toBeVisible();
  await pay.click();
  const msg = page.locator("main .text-danger, main [role=alert]").first();
  await expect(msg).toBeVisible();
  expect(await msg.innerText()).not.toMatch(/409|undefined|\[object|subaccount/i);
});
