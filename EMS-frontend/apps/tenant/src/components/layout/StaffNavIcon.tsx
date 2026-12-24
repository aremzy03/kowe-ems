import { cn } from "@/lib/cn";

const icons: Record<string, { d: string; viewBox?: string }> = {
  dashboard: {
    d: "M4 4h7v7H4V4zm9 0h7v4h-7V4zM4 13h7v7H4v-7zm9 6h7v4h-7v-4zm0-6h7v4h-7v-4z",
  },
  academics: {
    d: "M3 7.5L12 3l9 4.5v2.2L12 6.2 3 9.7V7.5zM5 11v6.2c2.2 1.2 4.5 1.8 7 1.8s4.8-.6 7-1.8V11L12 8.2 5 11z",
  },
  students: {
    d: "M12 12a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM5 19.5c.6-3.2 3.4-5 7-5s6.4 1.8 7 5",
  },
  classes: {
    // A classroom board on its stand.
    d: "M4 5h16v10H4V5zM8 9h5M8 12h3M9 15l-2 5M15 15l2 5",
  },
  staff: {
    d: "M8.5 11a2.75 2.75 0 100-5.5 2.75 2.75 0 000 5.5zM15.5 11.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM3.5 19c.5-2.6 2.6-4 5-4s4.5 1.4 5 4M13 15.2c1.8-.4 3.8.5 4.5 3.8",
  },
  enrollment: {
    d: "M8 4h8v3H8V4zM5 9h14v11H5V9zm4 3h6M9 15h4",
  },
  audit: {
    d: "M6 3h9l3 3v15H6V3zm3 6h6M9 12h6M9 15h4",
  },
  rollover: {
    d: "M4 12a8 8 0 0113.7-5.6L20 8.7V4m0 8a8 8 0 01-13.7 5.6L4 15.3V20",
  },
  assignments: {
    // A person beside the subject board they're assigned to.
    d: "M8 10.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM3.5 18.5c.5-2.6 2.2-4 4.5-4s4 1.4 4.5 4M14 5h7v10h-7V5zm2 3h3M16 11h2",
  },
  results: {
    // A rosette: published term results.
    d: "M12 14a5 5 0 100-10 5 5 0 000 10zM9 13l-1.5 8 4.5-2.5 4.5 2.5L15 13",
  },
  generateInvoices: {
    d: "M6 3h8l4 4v5M6 3v18h7M14 3v4h4M9 11h6M9 15h3M18 15v6M15 18h6",
  },
  manualPayment: {
    // A banknote: cash or a transfer recorded by hand.
    d: "M3 7h18v10H3V7zm9 7.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM6 10v4M18 10v4",
  },
  attendance: {
    d: "M8 3h8v2H8V3zM5 6h14v15H5V6zm3 5l3 3 5-6",
  },
  fees: {
    d: "M12 3v18M7 8c1.2-1.5 2.8-2 5-2s4 .8 5 2.5c.6 1 .4 2.3-1 3.2-1.2.8-3.2 1.1-4.8 1.5S8 14 7.5 15.5C7 17 8 19 12 19s4.2-.8 5-2",
  },
  marks: {
    d: "M5 20l9-9 3 3-9 9H5v-3zM15.5 6.5l2-2 3 3-2 2-3-3z",
  },
  components: {
    d: "M4 6h7v5H4V6zm9 0h7v5h-7V6zM4 13h7v5H4v-5zm9 0h7v5h-7v-5z",
  },
  broadsheet: {
    d: "M4 5h16v14H4V5zm0 4h16M8 5v14M12 9v10M16 9v10",
  },
  remarks: {
    d: "M5 5h14v10H9l-4 4V5z",
  },
  invoices: {
    d: "M7 3h10l3 4v14H4V3h3zm0 0v4h10M8 12h8M8 16h6",
  },
  payments: {
    d: "M3 8h18v10H3V8zm0 3h18M7 16h4",
  },
  account: {
    d: "M4 7h16v12H4V7zm3 4h6M7 15h4M16 7V5H8v2",
  },
  home: {
    d: "M4 11.5L12 5l8 6.5V20H4v-8.5zM10 20v-6h4v6",
  },
  more: {
    // Three dots in a rounded square: everything else.
    d: "M4 6a2 2 0 012-2h12a2 2 0 012 2v12a2 2 0 01-2 2H6a2 2 0 01-2-2V6zM8.25 12h.5M11.75 12h.5M15.25 12h.5",
  },
  owed: {
    d: "M4 6h16v12H4zM4 10h16M8 15h3M15 14.5l2 2m0-2l-2 2",
  },
  school: {
    d: "M12 3l7 3v5.2c0 4.3-2.9 7.7-7 9.8-4.1-2.1-7-5.5-7-9.8V6l7-3zM9 11.5l2 2 4-4",
  },
  notifications: {
    d: "M4 7h16l-8 6L4 7zm0 0v10h16V7",
  },
  setup: {
    d: "M9 6h11M9 12h11M9 18h11M4 5.5l1.2 1.2L7.5 4.5M4 11.5l1.2 1.2 2.3-2.2M4.5 18h2",
  },
  activity: {
    d: "M12 7v5l3 2M4.5 12a7.5 7.5 0 107.5-7.5A7.6 7.6 0 006 7.4M4 4v3.5h3.5",
  },
  // An archive box.
  oldRecords: {
    d: "M4 5h16v4H4V5zm1.5 4v10h13V9M10 13h4",
  },
  announcements: {
    d: "M4 10v4h3l6 4V6L7 10H4zM16 9.5a3.5 3.5 0 010 5M18.5 7a7 7 0 010 10",
  },
  discounts: {
    d: "M19 5L5 19M7.5 9a1.5 1.5 0 100-3 1.5 1.5 0 000 3zM16.5 18a1.5 1.5 0 100-3 1.5 1.5 0 000 3z",
  },
  calendar: {
    d: "M5 6h14v14H5V6zm0 4h14M9 4v4M15 4v4M9 14h2M13 14h2M9 17h2",
  },
  timetable: {
    d: "M4 5h16v15H4V5zm0 5h16M9 5v15M14.5 5v15M8 3v4M16 3v4",
  },
  transcripts: {
    d: "M7 3h7l4 4v14H7V3zm7 0v4h4M10 11h5M10 14h5M10 17h3",
  },
  report: {
    d: "M4 20h16M7 17v-5M12 17V7M17 17v-8",
  },
}

function iconKeyForHref(href: string): keyof typeof icons {
  if (href.endsWith("/academics")) return "academics";
  if (href.endsWith("/school")) return "school";
  if (href.endsWith("/owed")) return "owed";
  if (href.endsWith("/students") || href.endsWith("/teacher/class")) return "students";
  if (href.endsWith("/classes")) return "classes";
  if (href.endsWith("/staff")) return "staff";
  if (href.endsWith("/enrollment")) return "enrollment";
  if (href.endsWith("/rollover")) return "rollover";
  if (href.endsWith("/audit") || href.endsWith("/finance-log")) return "audit";
  if (href.endsWith("/assignments")) return "assignments";
  if (href.endsWith("/results")) return "results";
  if (href.endsWith("/invoices/generate")) return "generateInvoices";
  if (href.endsWith("/payments/manual")) return "manualPayment";
  if (href.endsWith("/attendance")) return "attendance";
  if (href.endsWith("/fees") || href.includes("fee-structures")) return "fees";
  if (href.endsWith("/marks") || href.endsWith("/grading")) return "marks";
  if (href.endsWith("/components")) return "components";
  if (href.endsWith("/broadsheet")) return "broadsheet";
  if (href.endsWith("/remarks")) return "remarks";
  if (href.endsWith("/notifications")) return "notifications";
  if (href.endsWith("/announcements")) return "announcements";
  if (href.endsWith("/activity")) return "activity";
  if (href.endsWith("/old-records")) return "oldRecords";
  if (href.endsWith("/setup")) return "setup";
  if (href.endsWith("/calendar")) return "calendar";
  if (href.endsWith("/discounts")) return "discounts";
  if (href.includes("/reports/")) return "report";
  if (href.endsWith("/transcripts")) return "transcripts";
  if (href.endsWith("/timetable")) return "timetable";
  if (href.includes("/invoices")) return "invoices";
  if (href.includes("/payments")) return "payments";
  if (href.includes("payment-account")) return "account";
  if (href.endsWith("/teacher") || href.endsWith("/parent")) return "home";
  if (href.endsWith("/more")) return "more";
  return "dashboard";
}

export function StaffNavIcon({
  href,
  className,
}: {
  href: string;
  className?: string;
}) {
  const key = iconKeyForHref(href);
  const icon = icons[key];
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      className={cn(className)}
      aria-hidden
    >
      <path
        d={icon.d}
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  );
}
