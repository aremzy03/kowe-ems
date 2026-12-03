import { apiFetch } from "@/lib/api/client";
import { downloadBlob } from "@/lib/api/assessment";

export type ExportParams = Record<string, string | undefined | null>;

/** The CSV export endpoints. Each takes the same filters as its page. */
export const EXPORT_PATHS = {
  students: "/api/academics/exports/students/",
  invoices: "/api/finance/exports/invoices/",
  payments: "/api/finance/exports/payments/",
  feesOwed: "/api/finance/exports/owed/",
  /** Takes from, to and export=csv (item 10e). */
  collections: "/api/finance/reports/collections/",
  classResults: "/api/assessment/exports/class-results/",
} as const;

export type ExportKind = keyof typeof EXPORT_PATHS;

function slug(text: string) {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

/** Fetch a CSV export with the current filters and save it. */
export async function downloadCsv(kind: ExportKind, params: ExportParams, name: string) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value) query.set(key, value);
  }
  const qs = query.toString();
  // DRF only advertises JSON, so a strict text/csv Accept would get 406.
  const bytes = await apiFetch<ArrayBuffer>(`${EXPORT_PATHS[kind]}${qs ? `?${qs}` : ""}`, {
    auth: true,
    headers: { Accept: "*/*" },
  });
  const today = new Date().toISOString().slice(0, 10);
  downloadBlob(new Blob([bytes], { type: "text/csv;charset=utf-8" }), `${slug(name)}-${today}.csv`);
}
