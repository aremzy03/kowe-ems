"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Button,
  buttonClass,
  Card,
  CardBody,
  Input,
  Label,
  Money,
  PageHeader,
  SectionError,
} from "@/components/ui";
import { financeApi } from "@/lib/api/finance";
import { trackCheckoutStarted } from "@/lib/analytics";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors, formatApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format-date";

function balanceOf(invoice: {
  outstanding_amount?: string;
  amount_due?: string;
  total_amount?: string;
  amount_paid?: string;
}): number {
  if (invoice.outstanding_amount != null && invoice.outstanding_amount !== "") {
    const remaining = Number(invoice.outstanding_amount);
    return Number.isFinite(remaining) ? Math.max(0, remaining) : 0;
  }
  const due = Number(invoice.amount_due ?? invoice.total_amount ?? 0);
  const paid = Number(invoice.amount_paid ?? 0);
  return Math.max(0, due - paid);
}

/** The fee names on an invoice, e.g. "School Uniform", so parents know what they're paying. */
function feeNames(inv: { line_items?: { kind?: string; name?: string }[] }): string {
  return (inv.line_items ?? [])
    .filter((line) => (line.kind ?? "fee") === "fee" && line.name)
    .map((line) => line.name)
    .join(", ");
}

function PayForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const invoiceId = searchParams.get("invoice");
  const invoiceIds = (searchParams.get("invoices") ?? "")
    .split(",")
    .map((id) => id.trim())
    .filter(Boolean);
  const ids = invoiceId ? [invoiceId] : invoiceIds;
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Part payment (item 12d): one invoice only; the combined checkout is full.
  const [mode, setMode] = useState<"full" | "part">("full");
  const [partAmount, setPartAmount] = useState("");

  const { data, isLoading, error: fetchError, refetch } = useQuery({
    queryKey: ["finance", "my-invoices"],
    queryFn: () => financeApi.myInvoices(),
  });
  const invoices = data ?? [];
  const loadError = data === undefined ? fetchError : null;

  const chosen = ids
    .map((id) => invoices.find((inv) => inv.id === id))
    .filter((inv) => inv != null);
  const payable = chosen.filter((inv) => balanceOf(inv) > 0);
  const total = payable.reduce((sum, inv) => sum + balanceOf(inv), 0);
  const unconfirmed = payable.flatMap((inv) =>
    (inv.payments ?? [])
      .filter((p) => p.gateway !== "manual" && p.status === "pending")
      .map((p) => ({ ...p, student_name: inv.student_name })),
  );

  const single = payable.length === 1;
  const part = single && mode === "part";
  const partValue = Number(partAmount.replace(/[,\s₦]/g, ""));
  const partError = !part
    ? null
    : !partAmount.trim()
      ? "Enter how much to pay now."
      : !Number.isFinite(partValue) || partValue <= 0
        ? "Enter an amount in naira, e.g. 50000."
        : partValue > total
          ? "That's more than the balance."
          : !/^\d+(\.\d{1,2})?$/.test(partAmount.replace(/[,\s₦]/g, ""))
            ? "Use at most 2 decimal places."
            : null;
  // A part payment with no valid amount yet has nothing to show, not the full balance.
  const charge = part ? (partError ? null : partValue) : total;

  async function pay() {
    if (payable.length === 0 || (part && partError)) return;
    setBusy(true);
    setError(null);
    try {
      const res =
        payable.length === 1
          ? await financeApi.initializePayment(
              part
                ? { invoice: payable[0].id, amount: partValue.toFixed(2) }
                : { invoice: payable[0].id },
            )
          : await financeApi.initializePayment({
              invoices: payable.map((inv) => inv.id),
            });
      if (res.authorization_url) {
        trackCheckoutStarted(payable.length, charge ?? 0);
        window.location.assign(res.authorization_url);
        return;
      }
      router.push(
        `/parent/fees/result?status=failed&reason=${encodeURIComponent("No authorization URL")}`,
      );
    } catch (err) {
      if (err instanceof ApiRequestError) {
        setError(mapDrfErrors(err.data).form ?? formatApiError(err, "Could not start the payment"));
      } else {
        setError(formatApiError(err, "Could not start the payment"));
      }
    } finally {
      setBusy(false);
    }
  }

  if (isLoading) {
    return (
      <Card>
        <CardBody>
          <p className="text-ink/70">Loading…</p>
        </CardBody>
      </Card>
    );
  }

  // Couldn't fetch the invoices: never say "Nothing to pay".
  if (loadError) {
    return (
      <div className="space-y-3">
        <SectionError compact what="this invoice" error={loadError} onRetry={() => void refetch()} />
        <Link href="/parent/fees" className="flex min-h-11 items-center justify-center text-sm font-medium text-ink/70 underline">
          Back to fees
        </Link>
      </div>
    );
  }

  if (payable.length === 0 || total <= 0) {
    return (
      <Card>
        <CardBody className="space-y-3">
          <p className="text-ink/75">Nothing to pay for this selection.</p>
          <Link href="/parent/fees" className={buttonClass({ variant: "secondary", size: "sm" })}>
            Back to fees
          </Link>
        </CardBody>
      </Card>
    );
  }

  return (
    <Card>
      <CardBody className="space-y-4">
        <div>
          <p className="text-sm text-ink/70">Paying for</p>
          <ul className="mt-2 space-y-2">
            {payable.map((inv) => (
              <li key={inv.id} className="flex items-start justify-between gap-3">
                <div>
                  <p className="font-heading font-bold">
                    {inv.student_name ?? "Student"}
                  </p>
                  <p className="text-sm text-ink/70">
                    {[inv.session_name, inv.term_name, feeNames(inv)].filter(Boolean).join(" · ") ||
                      "Invoice"}
                  </p>
                </div>
                <p className="font-semibold">
                  <Money amount={balanceOf(inv)} />
                </p>
              </li>
            ))}
          </ul>
        </div>

        {single ? (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">How much?</legend>
            <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
              <input
                type="radio"
                name="pay-mode"
                className="size-5 accent-accent-1 dark:accent-accent-1-ink"
                checked={mode === "full"}
                onChange={() => setMode("full")}
              />
              Pay the full balance
            </label>
            <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
              <input
                type="radio"
                name="pay-mode"
                className="size-5 accent-accent-1 dark:accent-accent-1-ink"
                checked={mode === "part"}
                onChange={() => setMode("part")}
              />
              Pay part now
            </label>
            {mode === "part" ? (
              <div>
                <Label htmlFor="part-amount">Amount (₦)</Label>
                <Input
                  id="part-amount"
                  inputMode="decimal"
                  autoComplete="off"
                  placeholder="e.g. 50000"
                  value={partAmount}
                  aria-invalid={Boolean(partAmount && partError) || undefined}
                  aria-describedby={partAmount && partError ? "part-amount-error" : undefined}
                  className="font-mono"
                  onChange={(e) => setPartAmount(e.target.value)}
                />
                {partAmount && partError ? (
                  <p id="part-amount-error" className="mt-1 text-sm text-danger-ink">
                    {partError}
                  </p>
                ) : null}
                {!partError ? (
                  <p className="mt-1 text-xs text-ink/70">
                    Balance after this payment: <Money amount={Math.max(0, total - partValue)} />
                  </p>
                ) : null}
              </div>
            ) : null}
          </fieldset>
        ) : null}

        <div className="rounded-[var(--radius-nb)] border-[1.5px] border-ink bg-paper px-4 py-3">
          <p className="text-sm text-ink/70">{part ? "Paying now" : "Amount due"}</p>
          <p className="text-3xl font-bold">
            {charge === null ? <span className="text-ink/60">₦ —</span> : <Money amount={charge} />}
          </p>
          {charge === null ? (
            <p className="mt-1 text-xs text-ink/70">Enter a valid amount above to see what you&apos;ll pay.</p>
          ) : null}
        </div>

        <p className="text-sm text-ink/70">
          {single
            ? "You will be redirected to Paystack. Confirm the amount before continuing."
            : "You will be redirected to Paystack. One charge covers every invoice listed above; paying part is only possible one invoice at a time."}
        </p>

        {unconfirmed.length ? (
          <div className="rounded-md border-2 border-ink bg-wash-warning p-3 text-sm" role="alert">
            <p className="font-semibold">An earlier payment isn&apos;t confirmed yet</p>
            <ul className="mt-1 list-disc pl-5">
              {unconfirmed.map((p) => (
                <li key={p.id}>
                  {p.student_name ?? "Student"}: <Money amount={Number(p.amount)} />, started{" "}
                  {formatDateTime(p.created_at)}
                </li>
              ))}
            </ul>
            <p className="mt-1">
              If money left your account for it, don&apos;t pay again.{" "}
              <Link href="/parent/fees" className="font-semibold underline">
                Check its status on the Fees page
              </Link>{" "}
              first. Continuing cancels that attempt and starts a new one.
            </p>
          </div>
        ) : null}
        {error ? (
          <p role="alert" className="text-sm text-danger-ink">
            {error}
          </p>
        ) : null}

        <Button className="w-full" onClick={() => void pay()} disabled={busy || Boolean(part && partError)}>
          {busy ? "Starting…" : "Continue to Paystack"}
        </Button>
        <Link
          href="/parent/fees"
          className="flex min-h-11 items-center justify-center text-sm font-medium text-ink/70 underline"
        >
          Cancel
        </Link>
      </CardBody>
    </Card>
  );
}

export default function ParentFeesPayPage() {
  return (
    <div className="mx-auto w-full max-w-md">
      <PageHeader
        title="Confirm payment"
        description="Review amount before Paystack checkout"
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
        <PayForm />
      </Suspense>
    </div>
  );
}
