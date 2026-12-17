"use client";

import { useEffect, useId, useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui";
import { Modal } from "@/components/ui/client";

/**
 * Unsaved-work guard for pages where staff type a lot before saving
 * (mark entry, the register, remarks).
 *
 * - `useUnsavedChanges(dirty, "scores")` marks the page as holding unsaved work.
 * - `confirmDiscard(proceed)` runs `proceed` straight away when nothing is
 *   unsaved, and otherwise asks first. Use it before an in-page switch that
 *   would throw the work away (another class, date or term).
 * - `<UnsavedChangesPrompt />`, mounted once in the shell, draws that question
 *   and also catches clicks on in-app links and the browser's Back button.
 *   Closing or reloading the tab gets the browser's own "Leave site?" prompt.
 *
 * Back works by keeping a spare copy of the current page on top of the
 * history while work is unsaved: Back lands on the real entry (same page),
 * and the prompt either puts the copy back or goes back once more.
 */

const unsaved = new Map<string, string>();
let ask: ((what: string, proceed: () => void) => void) | null = null;
const listeners = new Set<() => void>();
const changed = () => listeners.forEach((fn) => fn());
/** Set by the Discard answer so clearing the guard leaves history alone. */
let discarding = false;

export function useUnsavedChanges(dirty: boolean, what: string) {
  const id = useId();
  useEffect(() => {
    if (!dirty) return;
    unsaved.set(id, what);
    changed();
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => {
      unsaved.delete(id);
      changed();
      window.removeEventListener("beforeunload", onBeforeUnload);
    };
  }, [id, dirty, what]);
}

export function confirmDiscard(proceed: () => void) {
  const what = unsaved.values().next().value;
  if (what === undefined || !ask) {
    proceed();
    return;
  }
  ask(what, proceed);
}

/** An in-app link click that would leave the page, or null. */
function leavingHref(event: MouseEvent): string | null {
  if (event.defaultPrevented || event.button !== 0) return null;
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return null;
  const link = (event.target as Element | null)?.closest?.("a[href]");
  if (!(link instanceof HTMLAnchorElement)) return null;
  if (link.target && link.target !== "_self") return null;
  if (link.hasAttribute("download")) return null;
  const url = new URL(link.href, window.location.href);
  if (url.origin !== window.location.origin) return null;
  if (url.pathname === window.location.pathname && url.search === window.location.search) return null;
  return url.pathname + url.search + url.hash;
}

export function UnsavedChangesPrompt() {
  const router = useRouter();
  const [pending, setPending] = useState<{ what: string; proceed: () => void } | null>(null);

  useEffect(() => {
    ask = (what, proceed) => setPending({ what, proceed });
    // Capture phase on document runs before Next's <Link> handler on the
    // React root, so the navigation can be held until the user answers.
    const onClick = (event: MouseEvent) => {
      if (unsaved.size === 0) return;
      const href = leavingHref(event);
      if (!href) return;
      event.preventDefault();
      event.stopPropagation();
      ask?.(unsaved.values().next().value ?? "changes", () => router.push(href));
    };
    document.addEventListener("click", onClick, true);

    // Back button. `spare` is true while our copy of the page is on top.
    let spare = false;
    let swallow = 0;
    let passThrough = false;
    const pushSpare = () => {
      window.history.pushState({ ...window.history.state, koweSpare: true }, "", window.location.href);
      spare = true;
    };
    const sync = () => {
      if (unsaved.size > 0 && !spare) pushSpare();
      else if (unsaved.size === 0 && spare) {
        spare = false;
        if (discarding) return; // a navigation is on its way; the copy is harmless
        if (window.history.state?.koweSpare) {
          swallow += 1;
          window.history.back();
        }
      }
    };
    listeners.add(sync);
    sync();
    // Capture on window runs before Next's own popstate listener, so the
    // router never sees a Back we are holding.
    const onPopState = (event: PopStateEvent) => {
      if (passThrough) {
        passThrough = false;
        return;
      }
      if (swallow > 0) {
        swallow -= 1;
        event.stopImmediatePropagation();
        return;
      }
      if (!spare) return;
      // Back took the copy off; we are on the real entry for this page.
      spare = false;
      event.stopImmediatePropagation();
      if (unsaved.size === 0) return;
      ask?.(unsaved.values().next().value ?? "changes", () => {
        passThrough = true;
        window.history.back();
      });
    };
    window.addEventListener("popstate", onPopState, true);

    return () => {
      ask = null;
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("popstate", onPopState, true);
      listeners.delete(sync);
    };
  }, [router]);

  // "Keep editing" after Back: put the spare copy back on top.
  useEffect(() => {
    if (pending === null && unsaved.size > 0) changed();
  }, [pending]);

  const close = () => setPending(null);

  return (
    <Modal
      open={pending !== null}
      onClose={close}
      title="Discard unsaved changes?"
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={close}>
            Keep editing
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={() => {
              const proceed = pending?.proceed;
              // Drop the guard first: the page that held the work is about
              // to unmount, and the next page must not inherit it.
              discarding = true;
              unsaved.clear();
              changed();
              discarding = false;
              close();
              proceed?.();
            }}
          >
            Discard changes
          </Button>
        </>
      }
    >
      <p className="text-sm text-ink/80">
        Your {pending?.what ?? "changes"} aren&apos;t saved yet. If you go on, they&apos;ll be lost.
      </p>
    </Modal>
  );
}
