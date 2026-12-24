import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { test, expect, visit, watch, declineAnalytics } from "../lib/fixtures";
import { env, QA } from "../lib/env";
import type { BrowserContext } from "@playwright/test";

// Read-only. The platform admin's 2FA codes come from the owner, so this reuses
// a saved session: ours if there is one, else the one kowe.py saved.
const saved = resolve(QA, ".sessions/e2e_platform.json");
const fromPython = resolve(QA, ".sessions/platform.cookies");
test.describe.configure({ mode: "serial" });
test.skip(!existsSync(saved) && !existsSync(fromPython), "sign in first: python3 qa/lib/kowe.py login platform <code>");

let ctx: BrowserContext;
test.beforeAll(async ({ browser }) => {
  ctx = await browser.newContext({ baseURL: env.STAGING_PLATFORM, storageState: existsSync(saved) ? saved : undefined });
  if (!existsSync(saved))
    for (const line of readFileSync(fromPython, "utf8").split("\n")) {
      const m = line.match(/^Set-Cookie3: ([^=]+)="?([^";]*)"?;.*?path="([^"]+)"/);
      if (m) await ctx.addCookies([{ name: m[1], value: m[2], domain: new URL(env.STAGING_API).hostname, path: m[3], secure: true, httpOnly: m[1] !== "csrftoken", sameSite: m[1] === "csrftoken" ? "Lax" : "Strict" }]);
    }
});
// The app restores a session only when this flag says there was one.
test.beforeAll(() => ctx.addInitScript(() => localStorage.setItem("ems_platform_session_hint", "1")));
test.afterAll(async () => {
  writeFileSync(saved, JSON.stringify(await ctx.storageState()), { mode: 0o600 });
  await ctx.close();
});

for (const [path, heading] of [["/", /./], ["/tenants", /./], ["/bank-accounts", /./], ["/webhooks", /./], ["/account", /./]] as const)
  test(`platform opens ${path}`, async () => {
    const page = await ctx.newPage();
    const problems = watch(page);
    await visit(page, path);
    await expect(page.getByRole("heading", { level: 1 }).first()).toHaveText(heading);
    expect(new URL(page.url()).pathname).toBe(path);
    expect(problems).toEqual([]);
    await page.close();
  });

test("platform opens qa2 from the school list", async () => {
  const page = await ctx.newPage();
  const problems = watch(page);
  await visit(page, "/tenants");
  await declineAnalytics(page);
  await page.getByRole("link", { name: /QA Second School/ }).first().click();
  await page.waitForURL(/\/tenants\/.+/);
  await expect(page.getByRole("heading", { name: /QA Second School/ })).toBeVisible();
  expect(problems).toEqual([]);
  await page.close();
});
