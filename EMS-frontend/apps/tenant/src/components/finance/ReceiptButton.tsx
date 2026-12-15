"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { financeApi } from "@/lib/api/finance";

type ReceiptButtonProps = {
  paymentId: string;
  receiptNumber: string;
  /** Parent app: use the parent route (own children's payments only). */
  mine?: boolean;
  label?: string;
  variant?: "primary" | "secondary" | "ghost";
  size?: "sm" | "md";
  className?: string;
};

/** Downloads the payment's PDF receipt (receipt-RCT-2026-00001.pdf). */
export function ReceiptButton({
  paymentId,
  receiptNumber,
  mine = false,
  label = "Receipt",
  variant = "ghost",
  size = "sm",
  className,
}: ReceiptButtonProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    setBusy(true);
    setError(null);
    try {
      const blob = await financeApi.receiptPdf(paymentId, mine);
      downloadBlob(blob, `receipt-${receiptNumber}.pdf`);
    } catch (err) {
      setError(formatApiError(err, "Could not download the receipt"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="inline-flex flex-col items-end">
      <Button
        variant={variant}
        size={size}
        className={className}
        onClick={download}
        disabled={busy}
        aria-label={`Download receipt ${receiptNumber}`}
      >
        {busy ? "Preparing…" : label}
      </Button>
      {error ? <span role="alert" className="mt-1 text-xs text-danger-ink">{error}</span> : null}
    </span>
  );
}
