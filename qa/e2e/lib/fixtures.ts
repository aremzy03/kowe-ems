import { test as base, expect, type Browser, type BrowserContext, type Page } from "@playwright/test";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { env, QA, totp } from "./env";

export type Role = "admin" | "bursar" | "teacher" | "parent" | "parent2";
export const HOME: Record<Role, string> = {
  admin: "/admin", bursar: "/bursar", teacher: "/teacher", parent: "/parent", parent2: "/parent",
};
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

// Limits are per IP on the API: 5 logins or 2FA checks a minute, 30 refreshes a minute.
const authCalls: number[] = [];
export async function authSlot() {
  const now = Date.now();
  while (authCalls.length && now - authCalls[0] > 61_000) authCalls.shift();
  if (authCalls.length >= 4) {
    await sleep(61_000 - (now - authCalls[0]));
    authCalls.shift();
  }
  authCalls.push(Date.now());
}
let lastLoad = 0;
/** Full page load, spaced so the refresh limit is never the thing under test. */
export async function visit(page: Page, path: string) {
  await sleep(Math.max(0, lastLoad + 2300 - Date.now()));
  lastLoad = Date.now();
  await page.goto(path);
  await page.waitForLoadState("networkidle", { timeout: 20_000 }).catch(() => {});
}

export async function signIn(page: Page, role: Role) {
  const P = `QA2_${role.toUpperCase()}`;
  await visit(page, "/login");
  await page.getByLabel("Email").fill(env[`${P}_EMAIL`]);
  await page.locator("#password").fill(env[`${P}_PASSWORD`]);
  await authSlot();
  await page.locator("button[type=submit]").click();
  const secret = env[`${P}_TOTP_SECRET`];
  if (secret) {
    await page.waitForURL("**/2fa/verify");
    await enterTotp(page, secret);
  }
  await page.waitForURL((u) => u.pathname === HOME[role], { timeout: 30_000 });
}

/**
 * Answer the analytics prompt (EMS-frontend/docs/analytics.md) if it is up: it
 * covers the page. The answer is kept on the account, so each role sees it once.
 */
export async function declineAnalytics(page: Page) {
  const prompt = page.getByRole("dialog", { name: "Help improve Kowe" });
  const shown = await prompt.waitFor({ timeout: 3000 }).then(() => true, () => false);
  if (!shown) return;
  await prompt.getByRole("button", { name: "No thanks" }).click();
  await prompt.waitFor({ state: "hidden" });
}

export async function enterTotp(page: Page, secret: string) {
  for (let attempt = 0; attempt < 2; attempt++) {
    const code = totp(secret);
    for (let i = 0; i < 6; i++) await page.getByLabel(`Digit ${i + 1}`).fill(code[i]);
    await authSlot();
    const answer = page.waitForResponse((r) => r.url().includes("/2fa/verify/") && r.request().method() === "POST");
    const submit = page.locator("button[type=submit]");
    if (await submit.isEnabled().catch(() => false)) await submit.click().catch(() => {});
    if ((await answer).ok()) return;
    // A code is single use: wait for the next 30 s window.
    await sleep(30_000 - (Date.now() % 30_000) + 1000);
  }
  throw new Error("2FA was refused twice");
}

/** Everything a page did wrong while it was open. */
export function watch(page: Page) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`exception: ${e.message.slice(0, 300)}`));
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) problems.push(`console: ${m.text().slice(0, 300)}`);
  });
  page.on("response", (r) => {
    if (r.status() >= 400 && !r.url().includes("/ingest/")) problems.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`);
  });
  return problems;
}

type Fixtures = { as: (role: Role) => Promise<Page> };
type WorkerFixtures = { contexts: (role: Role) => Promise<BrowserContext> };

// Refresh tokens are single use, so each role has one browser context for the
// whole run. Its cookies are saved at the end and reused next time.
export const test = base.extend<Fixtures, WorkerFixtures>({
  contexts: [
    async ({ browser }, use) => {
      const open = new Map<Role, BrowserContext>();
      const file = (r: Role) => resolve(QA, ".sessions", `e2e_${r}.json`);
      await use(async (role) => {
        const have = open.get(role);
        if (have) return have;
        let ctx = await newContext(browser, existsSync(file(role)) ? file(role) : undefined);
        let page = await ctx.newPage();
        await visit(page, HOME[role]);
        await page.waitForURL((u) => u.pathname === HOME[role] || u.pathname === "/login", { timeout: 15_000 }).catch(() => {});
        await page.waitForTimeout(800);
        if (new URL(page.url()).pathname !== HOME[role]) {
          await ctx.close();
          ctx = await newContext(browser);
          page = await ctx.newPage();
          await signIn(page, role);
        }
        await declineAnalytics(page);
        await page.close();
        open.set(role, ctx);
        return ctx;
      });
      for (const [role, ctx] of open) {
        writeFileSync(file(role), JSON.stringify(await ctx.storageState()), { mode: 0o600 });
        await ctx.close();
      }
    },
    { scope: "worker", timeout: 240_000 },
  ],
  as: async ({ contexts }, use, info) => {
    const pages: Page[] = [];
    await use(async (role) => {
      info.setTimeout(info.timeout + 120_000);
      const page = await (await contexts(role)).newPage();
      pages.push(page);
      return page;
    });
    for (const [i, p] of pages.entries()) {
      if (info.status !== info.expectedStatus)
        await info.attach(`page-${i}`, { body: await p.screenshot({ fullPage: true }).catch(() => Buffer.alloc(0)), contentType: "image/png" });
      await p.close();
    }
  },
});

async function newContext(browser: Browser, storageState?: string) {
  const ctx = await browser.newContext({
    baseURL: env.QA2_URL, storageState, acceptDownloads: true,
    viewport: { width: 1366, height: 900 },
    userAgent: "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 kowe-qa-claude/1.0",
  });
  // LOCAL_APP=http://127.0.0.1:3100 serves the school app from a local build,
  // with the staging API and data, to check a fix before it is deployed.
  const local = process.env.LOCAL_APP;
  if (local)
    await ctx.route(`${env.QA2_URL}/**`, async (route) => {
      const u = new URL(route.request().url());
      if (u.pathname.startsWith("/ingest/")) return route.abort();
      return route.fulfill({ response: await route.fetch({ url: local + u.pathname + u.search, maxRedirects: 0 }) });
    });
  return ctx;
}

/** IDs and a signed-in API client for looking up state, via the Python helper's fixtures. */
export const ids = JSON.parse(readFileSync(resolve(QA, ".sessions/qa2_ids.json"), "utf8"));
export { expect };
