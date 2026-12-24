import type { MockRole } from "./session";

export type StaffNavItem = {
  href: string;
  label: string;
};

/**
 * A run of links in the staff sidebar. A section with no label sits at the
 * top, ungrouped (each role's home). Sections are ordered by how a term runs
 * for that role, not alphabetically.
 */
export type StaffNavSection = {
  id: string;
  label?: string;
  items: StaffNavItem[];
};

type StaffRole = "admin" | "teacher" | "bursar";

export const STAFF_NAV_SECTIONS: Record<StaffRole, StaffNavSection[]> = {
  admin: [
    { id: "home", items: [{ href: "/admin", label: "Dashboard" }] },
    {
      id: "people",
      label: "People",
      items: [
        { href: "/admin/students", label: "Students" },
        { href: "/admin/classes", label: "Classes" },
        { href: "/admin/enrollment", label: "Enrollment" },
        { href: "/admin/staff", label: "Staff" },
        { href: "/admin/assignments", label: "Assignments" },
      ],
    },
    {
      id: "teaching",
      label: "Teaching & results",
      items: [
        { href: "/admin/timetable", label: "Timetable" },
        { href: "/admin/attendance", label: "Attendance" },
        { href: "/admin/components", label: "Assessment scheme" },
        { href: "/admin/grading", label: "Grading scale" },
        { href: "/admin/results", label: "Results" },
        { href: "/admin/transcripts", label: "Transcripts" },
      ],
    },
    {
      id: "finance",
      label: "Finance",
      items: [
        { href: "/admin/fees", label: "Fees" },
        { href: "/admin/finance/owed", label: "Fees owed" },
        { href: "/admin/finance/invoices", label: "Invoices" },
        { href: "/admin/finance/payments", label: "Payments" },
        { href: "/admin/finance/discounts", label: "Discounts" },
        { href: "/admin/finance/reports/collections", label: "Collections by date" },
        { href: "/admin/finance/audit", label: "Finance log" },
        { href: "/admin/payment-account", label: "Payment account" },
      ],
    },
    {
      id: "messages",
      label: "Messages",
      items: [
        { href: "/admin/announcements", label: "Announcements" },
        { href: "/admin/notifications", label: "Notifications" },
      ],
    },
    {
      id: "setup",
      label: "School setup",
      items: [
        { href: "/admin/setup", label: "Setup checklist" },
        { href: "/admin/school", label: "School profile" },
        { href: "/admin/academics", label: "Academics" },
        { href: "/admin/calendar", label: "Calendar" },
        { href: "/admin/rollover", label: "Rollover & promotion" },
        { href: "/admin/activity", label: "Activity log" },
        { href: "/admin/old-records", label: "Old records" },
      ],
    },
  ],
  teacher: [
    { id: "home", items: [{ href: "/teacher", label: "Home" }] },
    {
      id: "classes",
      label: "My classes",
      items: [
        { href: "/teacher/class", label: "My class" },
        { href: "/teacher/attendance", label: "Attendance" },
        { href: "/teacher/timetable", label: "My timetable" },
      ],
    },
    {
      id: "marks",
      label: "Marks & results",
      items: [
        { href: "/teacher/marks", label: "Mark entry" },
        { href: "/teacher/broadsheet", label: "Broadsheet" },
        { href: "/teacher/remarks", label: "Remarks" },
        { href: "/teacher/components", label: "Components" },
      ],
    },
  ],
  bursar: [
    { id: "home", items: [{ href: "/bursar", label: "Dashboard" }] },
    {
      id: "billing",
      label: "Billing",
      items: [
        { href: "/bursar/fee-structures", label: "Fee structures" },
        { href: "/bursar/invoices/generate", label: "Generate invoices" },
        { href: "/bursar/invoices", label: "Invoices" },
        { href: "/bursar/discounts", label: "Discounts" },
      ],
    },
    {
      id: "money-in",
      label: "Money in",
      items: [
        { href: "/bursar/payments/manual", label: "Manual payment" },
        { href: "/bursar/payments", label: "Payments" },
        { href: "/bursar/owed", label: "Fees owed" },
        { href: "/bursar/students", label: "Student fees" },
      ],
    },
    {
      id: "records",
      label: "Records",
      items: [
        { href: "/bursar/reports/collections", label: "Collections by date" },
        { href: "/bursar/finance-log", label: "Finance log" },
        { href: "/bursar/payment-account", label: "Payment account" },
      ],
    },
  ],
};

/**
 * Roles whose nav is too long to show whole on a laptop. Their sections fold
 * shut; everyone else gets static section labels, since folding links that
 * already fit only hides them.
 */
export const STAFF_NAV_COLLAPSIBLE: Record<StaffRole, boolean> = {
  admin: true,
  teacher: false,
  bursar: false,
};

/** Every link for a role, in sidebar order. */
export const STAFF_NAV: Record<StaffRole, StaffNavItem[]> = {
  admin: STAFF_NAV_SECTIONS.admin.flatMap((section) => section.items),
  teacher: STAFF_NAV_SECTIONS.teacher.flatMap((section) => section.items),
  bursar: STAFF_NAV_SECTIONS.bursar.flatMap((section) => section.items),
};

export const MOCK_SESSION_TERM = "2025/2026 · First Term";

export function isStaffRole(
  role: MockRole | null | undefined,
): role is StaffRole {
  return role === "admin" || role === "teacher" || role === "bursar";
}

export function titleForPath(
  pathname: string,
  items: StaffNavItem[],
): string {
  const exact = items.find((item) => item.href === pathname);
  if (exact) return exact.label;
  const nested = items
    .filter((item) => item.href !== pathname && pathname.startsWith(`${item.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0];
  return nested?.label ?? items[0]?.label ?? "Kowe";
}
