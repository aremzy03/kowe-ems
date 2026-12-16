"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  buttonClass,
  Card,
  CardBody,
  PageHeader,
} from "@/components/ui";
import { financeApi, type VerifyReceipt } from "@/lib/api/finance";
import { ReceiptButton } from "@/components/finance/ReceiptButton";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors, formatApiError } from "@/lib/api/errors";
import { trackCheckoutReturned } from "@/lib/analytics";

function ResultPanel() {
  const searchParams = useSearchParams();
  const reference =
    searchParams.get("reference") ?? searchParams.get("trxref") ?? "";
  // "unknown": we couldn't tell either way (reference not found, or the
  // gateway didn't answer), so we must not tell a parent the payment failed.
  const [status, setStatus] = useState<"loading" | "success" | "failed" | "unknown">(
    reference ? "loading" : "failed",
  );
  const [message, setMessage] = useState<string>("");
  const [receipts, setReceipts] = useState<VerifyReceipt[]>([]);

  useEffect(() => {
    if (!reference) {
      setMessage("Missing payment reference.");
      setStatus("failed");
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const result = await financeApi.verifyPayment({ reference });
        if (!cancelled) {
          trackCheckoutReturned(true);
          setReceipts(result?.receipts ?? []);
          setStatus("success");
          setMessage("Payment verified with the school ledger.");
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiRequestError && err.status === 404) {
          setStatus("unknown");
          setMessage(
            `We couldn't find a payment with reference ${reference} on your account. If money left your account, don't pay again: give this reference to the school's bursar.`,
          );
        } else if (err instanceof ApiRequestError && err.status >= 400 && err.status < 500) {
          trackCheckoutReturned(false);
          setStatus("failed");
          setMessage(mapDrfErrors(err.data).form ?? formatApiError(err, "Paystack did not accept this payment."));
        } else {
          setStatus("unknown");
          setMessage(
            "We couldn't reach Paystack to confirm this payment. If money left your account, don't pay again. Check its status on the Fees page in a few minutes.",
          );
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reference]);

  const ok = status === "success";

  return (
    <Card>
      <CardBody className="space-y-4 text-center">
        <p
          className="text-2xl font-bold"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          {status === "loading"
            ? "Verifying payment…"
            : ok
              ? "Payment successful"
              : status === "unknown"
                ? "We couldn't confirm this payment"
                : "Payment failed"}
        </p>
        <p className="text-ink/75">{message}</p>
        {ok && receipts.length ? (
          <ul className="space-y-2 text-sm">
            {receipts.map((r) => (
              <li key={r.payment_id} className="flex items-center justify-center gap-3">
                <span style={{ fontFamily: "var(--font-mono)" }}>{r.receipt_number}</span>
                <ReceiptButton
                  paymentId={r.payment_id}
                  receiptNumber={r.receipt_number}
                  mine
                  label="Download receipt"
                  variant="secondary"
                />
              </li>
            ))}
          </ul>
        ) : null}
        {status !== "loading" ? (
          <div className="flex flex-col gap-2 sm:flex-row sm:justify-center">
            <Link href="/parent/fees" className={buttonClass()}>
              Back to fees
            </Link>
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

export default function ParentFeesResultPage() {
  return (
    <div className="mx-auto w-full max-w-md">
      <PageHeader
        title="Payment result"
        description="Confirming your payment with Paystack"
      />
      <Suspense
        fallback={
          <Card>
            <CardBody>
              <p className="text-ink/70">Loading…</p>
            </CardBody>
          </Card>
        }
      >
        <ResultPanel />
      </Suspense>
    </div>
  );
}
