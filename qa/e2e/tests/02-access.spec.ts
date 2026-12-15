import { test, expect, visit, signIn, enterTotp, authSlot, ids, HOME, type Role } from "../lib/fixtures";
import { env } from "../lib/env";

test.describe("signing in", () => {
  test("wrong password shows an error and stays on the form", async ({ page }) => {
    await visit(page, "/login");
    await page.getByLabel("Email").fill("nobody-e2e@example.com");
    await page.locator("#password").fill("wrong-password-1");
    await authSlot();
    await page.locator("button[type=submit]").click();
    await expect(page.locator("form [role=alert]")).toHaveText("Incorrect email or password.");
    expect(new URL(page.url()).pathname).toBe("/login");
  });

  test("admin must pass 2FA: a wrong code is refused, the right one opens setup", async ({ page }) => {
    await visit(page, "/login");
    await page.getByLabel("Email").fill(env.QA2_ADMIN_EMAIL);
    await page.locator("#password").fill(env.QA2_ADMIN_PASSWORD);
    await authSlot();
    await page.locator("button[type=submit]").click();
    await page.waitForURL("**/2fa/verify");
    await expect(page.getByLabel("Digit 1")).toBeVisible();
    const refused = page.waitForResponse((r) => r.url().includes("/2fa/verify/") && r.request().method() === "POST");
    for (let i = 0; i < 6; i++) await page.getByLabel(`Digit ${i + 1}`).fill("0");
    await authSlot();
    await page.locator("button[type=submit]").click({ timeout: 3000 }).catch(() => {});
    expect((await refused).status()).toBe(400);
    expect(new URL(page.url()).pathname).toBe("/2fa/verify");
    await enterTotp(page, env.QA2_ADMIN_TOTP_SECRET);
    await page.waitForURL(/\/admin/);
  });

  test("teacher signs in without 2FA, survives a reload, and is signed out fully", async ({ page }) => {
    await signIn(page, "teacher");
    await visit(page, "/teacher/marks");
    await expect(page.getByRole("heading", { name: "Mark entry" })).toBeVisible();
    await page.getByText("Log out").first().click();
    await page.waitForURL("**/login**");
    await visit(page, "/teacher");
    await page.waitForURL("**/login**");
  });

  test("a signed-out visitor is sent to the login page", async ({ page }) => {
    for (const p of ["/admin", "/bursar/invoices", "/teacher/marks", "/parent/fees"]) {
      await visit(page, p);
      await page.waitForURL("**/login**");
    }
  });

  test("password reset answers the same for an unknown email", async ({ page }) => {
    await visit(page, "/forgot-password");
    await page.getByLabel("Email").fill("nobody-e2e@example.com");
    await authSlot();
    await page.locator("button[type=submit]").click();
    await expect(page.getByText(/if .*(account|email)|check your (email|inbox)/i).first()).toBeVisible();
  });

  for (const [name, path] of [
    ["password reset", "/reset-password?uid=bad&token=bad"],
    ["staff invite", "/accept-invite?token=bad"],
    ["parent confirmation", "/parents/signup/confirm?token=bad"],
  ])
    test(`a bad ${name} link doesn't crash`, async ({ page }) => {
      const crashes: string[] = [];
      page.on("pageerror", (e) => crashes.push(e.message));
      await visit(page, path);
      await expect(page.locator("h1").first()).toBeVisible();
      expect(crashes).toEqual([]);
    });
});

const OFF_LIMITS: Partial<Record<Role, string[]>> = {
  parent: ["/admin", "/admin/students", "/bursar/payments", "/teacher/marks"],
  teacher: ["/admin/results", "/bursar/invoices", "/parent/fees"],
  bursar: ["/admin/staff", "/admin/results", "/teacher/marks", "/parent"],
  admin: ["/parent"],
};
for (const [role, paths] of Object.entries(OFF_LIMITS) as [Role, string[]][])
  test(`${role} can't open other roles' screens`, async ({ as }) => {
    const page = await as(role);
    for (const p of paths) {
      await visit(page, p);
      await page.waitForURL("**/403");
      await expect(page.getByText("You can't open this page")).toBeVisible();
    }
    await page.getByRole("button", { name: "Go to my dashboard" }).click();
    await page.waitForURL((u) => u.pathname.startsWith(HOME[role]));
  });

test("a parent can't open another child's record by changing the address", async ({ as }) => {
  const page = await as("parent2");
  await visit(page, `/parent/fees/pay?invoice=${ids.invoices[0]}`);
  await expect(page.locator("main").first()).not.toContainText("Okafor");
});
