"use client";

import { useEffect } from "react";

/**
 * Marks `[data-reveal]` elements with `data-in` as they scroll into view.
 * The hidden "before" states live in globals.css and only apply under
 * `html.js` with motion allowed, so the page is fully visible without JS.
 *
 * - `ink`   headings are written in, left to right
 * - `sheet` a card settles onto the page and its shadow presses down
 * - `rows`  the children are recorded one after another
 * - `ticks` a checklist ticks itself off in order
 */
export function ScrollReveal() {
  useEffect(() => {
    const els = Array.from(document.querySelectorAll<HTMLElement>("[data-reveal]"));
    for (const el of els) {
      const kind = el.dataset.reveal;
      if (kind === "rows" || kind === "ticks") {
        Array.from(el.children).forEach((child, i) => {
          (child as HTMLElement).style.setProperty("--i", String(Math.min(i, 6)));
        });
      }
    }
    // A fully clipped heading has no visible area, so the observer would
    // never see it arrive. Watch its parent block instead.
    const targets = new Map<Element, HTMLElement[]>();
    for (const el of els) {
      const watch = el.dataset.reveal === "ink" && el.parentElement ? el.parentElement : el;
      targets.set(watch, [...(targets.get(watch) ?? []), el]);
    }
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (!e.isIntersecting) continue;
          for (const el of targets.get(e.target) ?? []) el.dataset.in = "";
          io.unobserve(e.target);
        }
      },
      { threshold: 0, rootMargin: "0px 0px -12% 0px" },
    );
    targets.forEach((_, t) => io.observe(t));
    return () => io.disconnect();
  }, []);
  return null;
}
