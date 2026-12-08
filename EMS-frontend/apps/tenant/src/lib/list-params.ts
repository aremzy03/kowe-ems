"use client";

/**
 * Page and filters for a paged list, kept in the URL (pagination D3).
 *
 *   const list = useListParams({ defaults: { q: "", term: "" } });
 *   list.page; list.filters.term; list.setFilter("term", id);
 *   <Input value={list.searchInput} onChange={(e) => list.setSearch(e.target.value)} />
 *
 * - `?page=3&term=…&q=…`: Back, refresh and shared links keep the position.
 * - Changing any filter or the search resets the page to 1.
 * - Writes use `router.replace(…, { scroll: false })`: no history entry per
 *   keystroke, no jump to the top.
 * - The search (`q`) is debounced 300 ms before it reaches the URL;
 *   `searchInput` is the live text for the input box.
 * - Values equal to their default are left out of the URL.
 * - `prefix` lets two lists share one page: `{ prefix: "m" }` reads
 *   `mpage`, `mq`, `mrole`…
 *
 * IMPORTANT: this uses `useSearchParams`, so the page component that calls
 * it must render under a `<Suspense>` boundary or `next build` fails.
 * Pattern:
 *
 *   export default function Page() {
 *     return (
 *       <Suspense fallback={null}>
 *         <PageInner />
 *       </Suspense>
 *     );
 *   }
 */

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

export const SEARCH_DEBOUNCE_MS = 300;

type Defaults = Record<string, string>;

export type ListParams<F extends Defaults> = {
  page: number;
  /** Current filter values (URL value, or the default). Includes `q` if declared. */
  filters: F;
  /** The search box text, ahead of the debounced `filters.q`. */
  searchInput: string;
  setPage: (page: number) => void;
  setFilter: (key: keyof F & string, value: string) => void;
  /** Several filters at once (one URL write, page back to 1). */
  setFilters: (changes: Partial<F>) => void;
  setSearch: (value: string) => void;
};

export function useListParams<F extends Defaults>({
  prefix = "",
  defaults,
}: {
  prefix?: string;
  defaults: F;
}): ListParams<F> {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const defaultsRef = useRef(defaults);
  defaultsRef.current = defaults;
  const defaultsKey = JSON.stringify(defaults);

  const pageKey = `${prefix}page`;
  const rawPage = Number(params.get(pageKey) ?? "1");
  const page = Number.isInteger(rawPage) && rawPage > 0 ? rawPage : 1;

  const filters = useMemo(() => {
    const base = JSON.parse(defaultsKey) as F;
    const out = { ...base };
    for (const key of Object.keys(base)) {
      const value = params.get(`${prefix}${key}`);
      if (value !== null) (out as Defaults)[key] = value;
    }
    return out;
  }, [params, prefix, defaultsKey]);

  const write = useCallback(
    (changes: Record<string, string | null>) => {
      // Read the live URL, not the render's copy, so two quick writes don't
      // undo each other.
      const next = new URLSearchParams(window.location.search);
      for (const [key, value] of Object.entries(changes)) {
        const fallback = key === "page" ? "1" : defaultsRef.current[key];
        const full = `${prefix}${key}`;
        if (value === null || value === "" || value === fallback) next.delete(full);
        else next.set(full, value);
      }
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, prefix, router],
  );

  const setPage = useCallback(
    (n: number) => write({ page: n <= 1 ? null : String(Math.floor(n)) }),
    [write],
  );
  const setFilters = useCallback(
    (changes: Partial<F>) => write({ ...(changes as Record<string, string>), page: null }),
    [write],
  );
  const setFilter = useCallback(
    (key: keyof F & string, value: string) => write({ [key]: value, page: null }),
    [write],
  );

  const urlSearch = (filters as Defaults).q ?? "";
  const [searchInput, setSearchInput] = useState(urlSearch);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Back/forward or a shared link changed `q`: show it in the box, unless
  // the person is mid-typing.
  useEffect(() => {
    if (timer.current === null) setSearchInput(urlSearch);
  }, [urlSearch]);

  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current);
    },
    [],
  );

  const setSearch = useCallback(
    (value: string) => {
      setSearchInput(value);
      if (timer.current !== null) clearTimeout(timer.current);
      timer.current = setTimeout(() => {
        timer.current = null;
        write({ q: value.trim(), page: null });
      }, SEARCH_DEBOUNCE_MS);
    },
    [write],
  );

  return { page, filters, searchInput, setPage, setFilter, setFilters, setSearch };
}

/**
 * When `fetchPage` clamped an out-of-range page (D9), put the page it
 * actually returned into the URL. Skips placeholder data (the previous
 * page shown while the next one loads).
 */
export function useClampPage(
  list: Pick<ListParams<Defaults>, "page" | "setPage">,
  query: { data?: { page: number }; isPlaceholderData?: boolean },
) {
  const returned = query.isPlaceholderData ? undefined : query.data?.page;
  const { page, setPage } = list;
  useEffect(() => {
    if (returned !== undefined && returned < page) setPage(returned);
  }, [returned, page, setPage]);
}
