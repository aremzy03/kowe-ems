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
 *   and also catches clicks on in-app links. Closing or reloading the tab gets
 *   the browser's own "Leave site?" prompt.
 */

const unsaved = new Map<string, string>();
let ask: ((what: string, proceed: () => void) => void) | null = null;

export function useUnsavedChanges(dirty: boolean, what: string) {
  const id = useId();
  useEffect(() => {
    if (!dirty) return;
    unsaved.set(id, what);
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => {
      unsaved.delete(id);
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
    return () => {
      ask = null;
      document.removeEventListener("click", onClick, true);
    };
  }, [router]);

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
              unsaved.clear();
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
