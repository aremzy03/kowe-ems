import { readFileSync } from "node:fs";
import { test, expect, visit } from "../lib/fixtures";

test.describe.configure({ mode: "default" });
const stamp = Date.now();

test("attendance: teacher marks the register, admin and parent see it", async ({ as }) => {
  const t = await as("teacher");
  await visit(t, "/teacher/attendance");
  const note = `E2E ${stamp}`;
  await t.getByLabel("Okafor, Ada status").selectOption({ label: "Late" });
  await t.getByLabel("Okafor, Ada remarks").fill(note);
  const rest = t.getByRole("button", { name: "Mark unmarked present" });
  if (await rest.isEnabled()) await rest.click();
  await t.getByRole("button", { name: "Save register" }).click();
  await expect(t.getByText("Attendance saved.")).toBeVisible();
  await visit(t, "/teacher/attendance");
  await expect(t.getByLabel("Okafor, Ada remarks")).toHaveValue(note);

  const p = await as("parent");
  await visit(p, "/parent/attendance");
  await expect(p.getByRole("row", { name: new RegExp(note) })).toContainText("Late");

  const a = await as("admin");
  await visit(a, "/admin/attendance");
  await expect(a.locator("main")).toContainText("JSS1");
  await expect(a.locator("main")).not.toContainText("No attendance yet");
});

test("announcement: admin sends to the app only, parent reads it as plain text", async ({ as }) => {
  const a = await as("admin");
  await visit(a, "/admin/announcements");
  const title = `E2E notice ${stamp} <b>bold</b>`;
  await a.getByLabel("Title").fill(title);
  await a.getByLabel("Message").fill("Line one\n<img src=x onerror=window.__xss=1>");
  await a.getByLabel("Send to").selectOption({ label: "Whole school" });
  await a.getByLabel("Deliver by").selectOption({ label: "Parent app only" });
  await a.getByRole("button", { name: "Review and send" }).click();
  await a.getByRole("dialog").getByRole("button", { name: /^Send to \d+ guardian/ }).click();
  await expect(a.getByRole("dialog")).toBeHidden();
  await expect(a.locator("main")).toContainText(title);

  const p = await as("parent");
  await visit(p, "/parent/announcements");
  await expect(p.locator("main")).toContainText(title);
  expect(await p.evaluate(() => (window as { __xss?: number }).__xss)).toBeUndefined();

  const other = await as("parent2"); // no children, so not in the audience
  await visit(other, "/parent/announcements");
  await expect(other.locator("body")).not.toContainText(title);
});

test("transcript: request, issue, public check, revoke", async ({ as, page: visitor }) => {
  const purpose = `E2E ${stamp}`;
  const p = await as("parent");
  await visit(p, "/parent/results");
  await p.getByRole("button", { name: "Request a transcript" }).click();
  await p.getByLabel("What is it for?").fill(purpose);
  await p.getByRole("button", { name: "Send request" }).click();
  await expect(p.locator("#transcripts li", { hasText: purpose })).toBeVisible();

  const a = await as("admin");
  await visit(a, "/admin/transcripts");
  const row = a.getByRole("row", { name: new RegExp(purpose) });
  await row.getByRole("button", { name: "Issue" }).click();
  await expect(row).toContainText(/KWE-[A-Z0-9]{4}-[A-Z0-9]{4}/);
  const code = (await row.innerText()).match(/KWE-[A-Z0-9]{4}-[A-Z0-9]{4}/)![0];

  await visit(visitor, "/verify");
  await visitor.getByLabel("Transcript code").fill(code.toLowerCase().replace(/-/g, " "));
  await visitor.getByRole("button", { name: "Check" }).click();
  await visitor.waitForURL(`**/verify/${code}`);
  await expect(visitor.getByText("Valid transcript")).toBeVisible();
  await expect(visitor.locator("body")).toContainText("Okafor");

  await visit(p, "/parent/results");
  const download = p.waitForEvent("download", { timeout: 45_000 });
  await p.locator("#transcripts li", { hasText: purpose }).getByRole("button", { name: "Download" }).click();
  expect(readFileSync(await (await download).path()).subarray(0, 4).toString()).toBe("%PDF");

  await a.getByRole("tab", { name: "Issued" }).click();
  await a.getByRole("row", { name: new RegExp(code) }).getByRole("button", { name: "Revoke" }).click();
  await a.getByLabel("Reason").fill("E2E test");
  await a.getByRole("dialog").getByRole("button", { name: "Revoke" }).click();
  await expect(a.getByRole("row", { name: new RegExp(code) })).toContainText("Revoked");

  await visit(visitor, `/verify/${code}`);
  await expect(visitor.getByText("Not valid: withdrawn by the school")).toBeVisible();
  await visit(visitor, "/verify/KWE-AAAA-AAAA");
  await expect(visitor.getByText("No transcript with that code")).toBeVisible();
});

test("student: add, place in class, link a parent, edit, delete", async ({ as }) => {
  const last = `Etoe${String(stamp).slice(-6)}`;
  const adm = `E2E-${String(stamp).slice(-6)}`;
  const a = await as("admin");
  await visit(a, "/admin/students");
  await a.getByRole("button", { name: "Add student" }).click();
  const d = a.getByRole("dialog");
  await d.getByLabel("First name").fill("Temi");
  await d.getByLabel("Last name").fill(last);
  await d.getByLabel("Date of birth").fill("2014-05-06");
  await d.getByLabel("Gender").selectOption({ label: "Female" });
  await d.getByLabel("Admission #").fill(adm);
  await d.getByLabel("Admission date").fill("2026-09-07");
  await d.getByRole("button").last().click();
  await expect(d).toBeHidden();
  await visit(a, `/admin/students?q=${adm}`);
  await a.getByLabel("Search").fill(adm);
  const row = a.getByRole("row", { name: new RegExp(adm) });
  await expect(row).toBeVisible();
  const code = (await row.getByRole("button", { name: /^Copy linking code/ }).getAttribute("aria-label"))!.split(" ").pop()!;

  // Same admission number again must be refused.
  await a.getByRole("button", { name: "Add student" }).click();
  await d.getByLabel("First name").fill("Copy");
  await d.getByLabel("Last name").fill(last);
  await d.getByLabel("Date of birth").fill("2014-05-06");
  await d.getByLabel("Admission #").fill(adm);
  await d.getByLabel("Admission date").fill("2026-09-07");
  await d.getByRole("button").last().click();
  await expect(d.locator(".text-danger, [role=alert]").first()).toBeVisible();

  await visit(a, "/admin/enrollment");
  await a.getByRole("combobox", { name: "Student" }).fill(adm);
  await a.getByRole("option", { name: new RegExp(adm) }).first().click();
  await a.locator("#enroll-session").selectOption({ index: 1 }).catch(() => {});
  await a.locator("#enroll-term").selectOption({ index: 1 });
  await a.locator("#enroll-class").selectOption({ label: "JSS1" });
  await a.locator("#enroll-arm").selectOption({ label: "A" });
  await a.locator("#enroll-arm").locator("xpath=following::button[1]").click();
  // The list is paged and sorted by name, so look the student up.
  await expect(a.getByRole("combobox", { name: "Student" })).not.toHaveValue(new RegExp(adm));
  await a.getByRole("searchbox", { name: "Search" }).fill(adm);
  await expect(a.getByRole("row", { name: new RegExp(last) })).toBeVisible();

  const p = await as("parent2");
  await visit(p, "/link-student");
  await p.getByLabel("Linking code").fill("ZZZZ-ZZZZ");
  await p.getByRole("button", { name: "Link student" }).click();
  await expect(p.locator("p.text-danger")).toBeVisible();
  await p.getByLabel("Linking code").fill(code);
  await p.getByRole("button", { name: "Link student" }).click();
  await expect(p.getByText(/^Linked .*Temi/)).toBeVisible();
  await visit(p, "/parent");
  await expect(p.locator("main")).toContainText("Temi");

  await visit(a, "/admin/students");
  await a.getByLabel("Search").fill(adm);
  await row.getByRole("button", { name: /^Edit/ }).click();
  await d.getByLabel("First name").fill("Temitope");
  await d.getByRole("button", { name: /^Save/ }).click();
  await expect(row).toContainText("Temitope");
  await row.getByRole("button", { name: /^Delete/ }).click();
  await d.getByRole("button", { name: "Delete" }).click();
  await expect(row).toHaveCount(0);
  await visit(p, "/parent");
  await expect(p.locator("main")).not.toContainText("Temi");
});
