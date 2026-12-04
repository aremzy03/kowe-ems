import { apiFetch } from "@/lib/api/client";

type Page<T> = { results?: T[]; next?: string | null };

function toPath(url: string): string {
  try {
    const parsed = new URL(url);
    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return url;
  }
}

/**
 * Read every page of a paginated list (API default 200 rows a page).
 * Stops after ``maxPages`` so a runaway list cannot hang the screen.
 * Accepts un-paginated arrays too.
 */
export async function fetchAllPages<T>(path: string, maxPages = 50): Promise<T[]> {
  const out: T[] = [];
  let next: string | null = path;
  for (let page = 0; next && page < maxPages; page += 1) {
    const data: Page<T> | T[] = await apiFetch<Page<T> | T[]>(next, { auth: true });
    if (Array.isArray(data)) return data;
    out.push(...(data.results ?? []));
    next = data.next ? toPath(data.next) : null;
  }
  return out;
}
