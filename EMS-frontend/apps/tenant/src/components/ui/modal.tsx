"use client";

import {
  useCallback,
  useEffect,
  useId,
  useRef,
  type ReactNode,
} from "react";
import { cn } from "@/lib/cn";
import { Button } from "./button";

export type ModalProps = {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
  /** `drawer` slides in from the right edge; full screen on phones. */
  variant?: "dialog" | "drawer";
  id?: string;
};

const SURFACE = {
  dialog: cn(
    "fixed inset-0 m-auto max-h-[90vh] w-[min(100%-2rem,28rem)] overflow-auto",
    "rounded-[var(--radius-nb-lg)] border-[3.5px] border-ink shadow-nb-xl",
  ),
  drawer: cn(
    "fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-none sm:w-[min(100%,40rem)]",
    "overflow-hidden border-0 border-ink sm:border-l-[3.5px] sm:shadow-nb-xl",
  ),
};

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  className,
  variant = "dialog",
  id,
}: ModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open && !dialog.open) {
      opener.current = document.activeElement as HTMLElement | null;
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
    if (!open && opener.current) {
      // Hand focus back to whatever opened the dialog, if it is still there.
      const back = opener.current;
      opener.current = null;
      if (back.isConnected) back.focus();
    }
  }, [open]);

  const handleClose = useCallback(() => {
    onClose();
  }, [onClose]);

  return (
    <dialog
      ref={dialogRef}
      id={id}
      aria-labelledby={titleId}
      className={cn(
        SURFACE[variant],
        "bg-paper-card p-0 backdrop:bg-charcoal/50 dark:backdrop:bg-black/60",
        "open:flex open:flex-col",
        className,
      )}
      onClose={handleClose}
      onClick={(e) => {
        if (e.target === dialogRef.current) handleClose();
      }}
    >
      <div className="flex items-start justify-between gap-3 border-b-[2.5px] border-ink p-4">
        <h2
          id={titleId}
          className="text-xl font-bold"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          {title}
        </h2>
        <Button
          variant="ghost"
          size="sm"
          aria-label="Close dialog"
          onClick={handleClose}
          className="shrink-0"
        >
          ✕
        </Button>
      </div>
      <div className="flex-1 overflow-auto p-4">{children}</div>
      {footer ? (
        <div className="flex flex-wrap justify-end gap-2 border-t-[2.5px] border-ink p-4">
          {footer}
        </div>
      ) : null}
    </dialog>
  );
}

/** Alias for teams expecting Dialog naming */
export const Dialog = Modal;
