"use client";

import { useEffect } from "react";

/**
 * Set the tab title, e.g. "Assignments · Test Academy · Kowe".
 *
 * Neither a rendered <title> nor one write to document.title is enough: the
 * layout's metadata puts its own <title>Kowe</title> into <head> on a full
 * load and again after client navigation, and the browser shows the first
 * one. So while the page is open, put this title back whenever <head> changes.
 */
export function usePageTitle(page: string, schoolName?: string | null) {
  const title = [page, schoolName, "Kowe"].filter(Boolean).join(" · ");
  useEffect(() => {
    const apply = () => {
      if (document.title !== title) document.title = title;
    };
    apply();
    const observer = new MutationObserver(apply);
    observer.observe(document.head, { childList: true, subtree: true, characterData: true });
    return () => observer.disconnect();
  }, [title]);
}
