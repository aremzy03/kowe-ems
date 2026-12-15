"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import { formatApiError } from "@/lib/api/errors";
import { downloadCsv, type ExportKind, type ExportParams } from "@/lib/api/exports";

export type ExportButtonProps = {
  kind: ExportKind;
  /** The page's current filters; empty values are left out. */
  params?: ExportParams;
  /** File name stem, e.g. "invoices" → invoices-2026-12-02.csv */
  name: string;
  label?: string;
  disabled?: boolean;
};

/** "Download CSV" for a list, using the same filters as the page. */
export function ExportButton({
  kind,
  params = {},
  name,
  label = "Download CSV",
  disabled,
}: ExportButtonProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      await downloadCsv(kind, params, name);
    } catch (err) {
      setError(formatApiError(err, "Could not download the file"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="inline-flex flex-col items-end gap-1">
      <Button
        type="button"
        variant="secondary"
        size="sm"
        onClick={run}
        disabled={disabled || busy}
        className="whitespace-nowrap"
      >
        {busy ? "Preparing…" : label}
      </Button>
      {error ? (
        <span role="alert" className="text-xs text-danger-ink">
          {error}
        </span>
      ) : null}
    </span>
  );
}
