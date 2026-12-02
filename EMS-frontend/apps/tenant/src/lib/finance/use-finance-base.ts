"use client";

import { usePathname } from "next/navigation";

/**
 * Finance pages are shared by bursars (/bursar/…) and school admins
 * (/admin/finance/…). Links inside them use this base so each role stays
 * in its own section of the app.
 */
export function useFinanceBase(): string {
  const pathname = usePathname() ?? "";
  return pathname.startsWith("/admin") ? "/admin/finance" : "/bursar";
}
