import { mkdirSync, writeFileSync } from "node:fs";
import { test, expect, visit, watch, ids, type Role } from "../lib/fixtures";

// Every screen opens for the role that owns it: it stays on its URL, shows a
// heading, and makes no failed request and no console error.
const fin = (b: string) => ["invoices", "invoices/generate", `invoices/${ids.invoices[0]}`, "payments", "payments/manual", "students", `students/${ids.students[0]}`, "reports/collections", "owed", "discounts"].map((p) => `${b}/${p}`);
const PAGES: Partial<Record<Role, string[]>> = {
  admin: [
    "/admin", "/admin/setup", "/admin/setup/parents", "/admin/school", "/admin/academics", "/admin/calendar",
    "/admin/staff", "/admin/staff/import", "/admin/assignments", "/admin/students", "/admin/students/import",
    `/admin/students/${ids.students[0]}`, "/admin/enrollment", "/admin/rollover", "/admin/attendance",
    "/admin/timetable", "/admin/timetable/bells", "/admin/components", "/admin/grading", "/admin/results",
    "/admin/transcripts", "/admin/announcements", "/admin/notifications", "/admin/activity",
    "/admin/fee-structures", "/admin/fees", "/admin/payment-account", ...fin("/admin/finance"), "/admin/finance/audit", "/profile",
  ],
  bursar: ["/bursar", "/bursar/fee-structures", "/bursar/payment-account", ...fin("/bursar"), "/bursar/finance-log", "/profile"],
  teacher: ["/teacher", "/teacher/class", "/teacher/marks", "/teacher/attendance", "/teacher/broadsheet", "/teacher/components", "/teacher/remarks", "/teacher/timetable", "/profile"],
  parent: ["/parent", "/parent/students", "/parent/fees", "/parent/fees/pay", "/parent/results", "/parent/attendance", "/parent/timetable", "/parent/calendar", "/parent/announcements", "/parent/account", "/parent/more", "/link-student"],
};
// The admin home forwards to the checklist until setup is finished.
const FORWARDS: Record<string, RegExp> = { "/admin": /^\/admin(\/setup)?$/ };
const dump = process.env.DUMP_ARIA;

for (const [role, paths] of Object.entries(PAGES) as [Role, string[]][])
  for (const path of paths) {
    const name = path.replace(/[0-9a-f]{8}-[0-9a-f-]{27}/, "<id>");
    test(`${role} opens ${name}`, async ({ as }) => {
      const page = await as(role);
      const problems = watch(page);
      await visit(page, path);
      await expect(page.locator("h1").first()).toBeVisible();
      await page.waitForTimeout(700);
      if (dump) {
        mkdirSync(dump, { recursive: true });
        writeFileSync(`${dump}/${role}${name.replace(/\W+/g, "_")}.yml`, `# ${new URL(page.url()).pathname}\n` + (await page.locator("main").first().ariaSnapshot()));
      }
      expect(new URL(page.url()).pathname).toMatch(FORWARDS[name] ?? new RegExp(`^${path}$`));
      const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect.soft(wide, "horizontal overflow in px").toBeLessThanOrEqual(1);
      expect(problems).toEqual([]);
    });
  }
