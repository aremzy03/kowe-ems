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

/** Rows per page on every paged table screen (D2). Pickers keep the API default. */
export const LIST_PAGE_SIZE = 50;

export type PageResult<T> = {
  /** Total rows matching the filters, across every page. */
  count: number;
  results: T[];
  /** The page actually returned (after the out-of-range clamp). */
  page: number;
};

export type PageParams = Record<string, string | number | boolean | null | undefined>;

function withParams(path: string, params: PageParams): string {
  const [base, existing] = path.split("?");
  const search = new URLSearchParams(existing ?? "");
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const qs = search.toString();
  return qs ? `${base}?${qs}` : base;
}

function isNotFound(error: unknown): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "status" in error &&
    (error as { status: unknown }).status === 404
  );
}

/**
 * Read one page of a table (always ``page_size=LIST_PAGE_SIZE``).
 *
 * Out-of-range pages (``?page=40`` after a filter shrank the list) fall
 * back to the last page instead of erroring (D9): the API's 404 for an
 * invalid page is caught, page 1 tells us the count, and the last page is
 * fetched. ``result.page`` says which page came back so the caller can fix
 * the URL.
 */
export async function fetchPage<T>(
  path: string,
  params: PageParams & { page?: number } = {},
): Promise<PageResult<T>> {
  const page = Math.max(1, Math.floor(Number(params.page) || 1));
  const read = (n: number) =>
    apiFetch<{ count?: number; results?: T[] } | T[]>(
      withParams(path, { ...params, page: n, page_size: LIST_PAGE_SIZE }),
      { auth: true },
    ).then((data): PageResult<T> => {
      if (Array.isArray(data)) return { count: data.length, results: data, page: 1 };
      return { count: data.count ?? 0, results: data.results ?? [], page: n };
    });
  try {
    return await read(page);
  } catch (error) {
    if (page <= 1 || !isNotFound(error)) throw error;
    const first = await read(1);
    const last = pageCount(first.count);
    return last <= 1 ? first : read(last);
  }
}

/** Number of pages for ``count`` rows (at least 1). */
export function pageCount(count: number, pageSize = LIST_PAGE_SIZE): number {
  return Math.max(1, Math.ceil(count / pageSize));
}
