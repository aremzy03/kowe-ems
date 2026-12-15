import { test, expect, visit } from "../lib/fixtures";

// Parents and most teachers are on phones: nothing may scroll sideways.
const SCREENS = {
  parent: ["/parent", "/parent/fees", "/parent/results", "/parent/attendance", "/parent/timetable", "/parent/calendar", "/parent/announcements", "/parent/account", "/parent/more"],
  teacher: ["/teacher", "/teacher/marks", "/teacher/attendance", "/teacher/broadsheet", "/teacher/remarks", "/teacher/timetable"],
  bursar: ["/bursar", "/bursar/invoices", "/bursar/payments", "/bursar/payments/manual", "/bursar/reports/collections"],
  admin: ["/admin/setup", "/admin/students", "/admin/results", "/admin/staff", "/admin/timetable", "/admin/finance/invoices"],
} as const;
for (const [role, paths] of Object.entries(SCREENS))
  for (const path of paths)
    test(`${role} ${path} fits a 360px phone`, async ({ as }) => {
      const page = await as(role as keyof typeof SCREENS);
      await page.setViewportSize({ width: 360, height: 740 });
      await visit(page, path);
      await expect(page.locator("h1").first()).toBeVisible();
      await page.waitForTimeout(500);
      const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(wide, "horizontal overflow in px").toBeLessThanOrEqual(1);
    });
