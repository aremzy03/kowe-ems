import type { Term } from "@/lib/api/academics";

/** Terms in the order they run: by start date, then name. */
export function termsInOrder(terms: readonly Term[]): Term[] {
  return [...terms].sort(
    (a, b) =>
      (a.start_date ?? "").localeCompare(b.start_date ?? "") ||
      a.name.localeCompare(b.name, undefined, { numeric: true }),
  );
}

/** "2026/2027 · 2nd term" */
export function termLabel(term: Term) {
  return term.session_name ? `${term.session_name} · ${term.name} term` : `${term.name} term`;
}
