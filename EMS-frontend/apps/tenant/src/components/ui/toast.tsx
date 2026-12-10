"use client";

import { useEffect, useRef } from "react";
import { cn } from "@/lib/cn";

export type ToastProps = {
  open: boolean;
  message: string;
  onClose: () => void;
  durationMs?: number;
  className?: string;
};

/** Lightweight inline toast — no external toast library in the shell. */
export function Toast({
  open,
  message,
  onClose,
  durationMs = 2800,
  className,
}: ToastProps) {
  const ref = useRef<HTMLDivElement>(null);

  // A manual popover sits in the top layer, so the toast shows above an open
  // dialog or drawer instead of behind its backdrop.
  useEffect(() => {
    const el = ref.current;
    if (!open || !el || typeof el.showPopover !== "function") return;
    try {
      el.showPopover();
    } catch {
      /* already showing */
    }
  }, [open, message]);

  useEffect(() => {
    if (!open) return;
    const id = window.setTimeout(onClose, durationMs);
    return () => window.clearTimeout(id);
  }, [open, message, onClose, durationMs]);

  if (!open) return null;

  return (
    <div
      ref={ref}
      popover="manual"
      role="status"
      aria-live="polite"
      className={cn(
        "fixed inset-auto bottom-24 left-1/2 z-50 m-0 w-[min(100%-2rem,22rem)] -translate-x-1/2 text-ink",
        "rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-paper-card px-4 py-3 text-sm font-medium shadow-nb-lg lg:bottom-8",
        className,
      )}
    >
      {message}
    </div>
  );
}
