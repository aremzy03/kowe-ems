"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  Input,
  Label,
  Money,
  PageHeader,
  Select,
} from "@/components/ui";
import Link from "next/link";
import { StudentSearchField } from "@/components/academics/StudentSearchField";
import { ReceiptButton } from "@/components/finance/ReceiptButton";
import { financeApi, type Invoice, type ManualPaymentResult } from "@/lib/api/finance";
import { useFinanceBase } from "@/lib/finance/use-finance-base";
import { formatApiError } from "@/lib/api/errors";
import { formatNaira } from "@/lib/format-money";

function moneyAmount(value?: string): number {
  const parsed = Number(value ?? 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

/** Fee names on the invoice, so two invoices for one student can be told apart. */
function feeNames(inv: Invoice): string {
  return (inv.line_items ?? [])
    .filter((line) => (line.kind ?? "fee") === "fee" && line.name)
    .map((line) => line.name)
    .join(", ");
}

function studentLabel(inv: Invoice): string {
  const who = inv.student_name || "Student";
  return inv.admission_number ? `${who} (${inv.admission_number})` : who;
}

/** The student is already chosen, so the option names the term, fees and balance. */
function invoiceLabel(inv: Invoice): string {
  const term = [inv.session_name, inv.term_name].filter(Boolean).join(" ");
  const due = formatNaira(moneyAmount(inv.outstanding_amount ?? inv.total_amount));
  return [term || "Invoice", feeNames(inv), `${due} outstanding`].filter(Boolean).join(" · ");
}

/** "50,000" and "₦ 50,000.00" are what people type; the API wants 50000.00. */
function cleanAmount(value: string): string {
  return value.replace(/[₦,\s]/g, "");
}

function ManualPaymentForm() {
  const searchParams = useSearchParams();
  const presetInvoice = searchParams.get("invoice") ?? "";
  const appliedPreset = useRef(false);
  const qc = useQueryClient();

  // Pick the student first (type-to-search, D6), then one of their invoices.
  const [student, setStudent] = useState("");
  const [studentName, setStudentName] = useState<string | undefined>(undefined);
  const preset = useQuery({
    queryKey: ["finance", "invoice", presetInvoice],
    queryFn: () => financeApi.getInvoice(presetInvoice),
    enabled: Boolean(presetInvoice),
  });
  const invoices = useQuery({
    queryKey: ["finance", "invoices", "student", student],
    // A student has a handful of invoices: read them all.
    queryFn: () => financeApi.listInvoices({ student }),
    enabled: Boolean(student),
  });

  const [invoice, setInvoice] = useState("");
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  const financeBase = useFinanceBase();
  // Last recorded payment, shown with its receipt until the next one.
  const [recorded, setRecorded] = useState<(ManualPaymentResult & { who: string }) | null>(null);
  const [error, setError] = useState<string | null>(null);

  const chooseInvoice = useCallback((id: string, rows: Invoice[]) => {
    setInvoice(id);
    const row = rows.find((item) => item.id === id);
    const due = row?.outstanding_amount ?? "";
    setAmount(due && due !== "0.00" ? due : "");
  }, []);

  // A "Record" link from an invoice: select its student, then the invoice.
  useEffect(() => {
    const row = preset.data;
    if (appliedPreset.current || !row?.student) return;
    appliedPreset.current = true;
    setStudent(row.student);
    setStudentName(studentLabel(row));
    chooseInvoice(row.id, [row]);
  }, [preset.data, chooseInvoice]);

  const selected = (invoices.data ?? []).find((row) => row.id === invoice);

  const idempotencyKey = useRef(newIdempotencyKey());
  const save = useMutation({
    mutationFn: () =>
      financeApi.manualPayment({
        invoice,
        amount: cleanAmount(amount),
        method,
        notes: reference,
        // Same key on a retry → the API returns the first receipt instead
        // of recording the money twice.
        idempotency_key: idempotencyKey.current,
      }),
    onSuccess: (result) => {
      idempotencyKey.current = newIdempotencyKey();
      setRecorded({ ...result, who: selected ? studentLabel(selected) : (studentName ?? "") });
      setError(null);
      setReference("");
      setInvoice("");
      setAmount("");
      void qc.invalidateQueries({ queryKey: ["finance"] });
      void qc.invalidateQueries({ queryKey: ["academics", "student-profile"] });
    },
    onError: (err) => {
      setError(
        formatApiError(err, "Could not record the payment. Try again."),
      );
    },
  });

  return (
    <div className="space-y-4">
    {recorded ? (
      <Card>
        <CardBody className="space-y-3">
          <p className="font-semibold" style={{ fontFamily: "var(--font-heading)" }}>
            {recorded.replayed ? "Already recorded" : "Payment recorded"}:{" "}
            <Money amount={moneyAmount(recorded.amount)} />
            {recorded.who ? ` for ${recorded.who}` : ""}
          </p>
          {recorded.receipt_number ? (
            <p className="text-sm text-ink/75">
              Receipt{" "}
              <span className="font-semibold" style={{ fontFamily: "var(--font-mono)" }}>
                {recorded.receipt_number}
              </span>
              . Print it or send the PDF to the parent.
            </p>
          ) : null}
          <div className="flex flex-wrap items-start gap-2">
            {recorded.receipt_number ? (
              <ReceiptButton
                paymentId={recorded.payment_id}
                receiptNumber={recorded.receipt_number}
                label="Download receipt"
                variant="primary"
              />
            ) : null}
            <Link
              href={`${financeBase}/invoices/${recorded.invoice}`}
              className="self-center text-sm font-medium underline"
            >
              View invoice
            </Link>
          </div>
        </CardBody>
      </Card>
    ) : null}
    <Card>
      <CardBody className="space-y-3">
        <div>
          <Label htmlFor="manual-student">Student</Label>
          <StudentSearchField
            id="manual-student"
            source="finance"
            value={student}
            selectedLabel={studentName}
            onChange={(id) => {
              setStudent(id);
              setStudentName(undefined);
              setInvoice("");
              setAmount("");
            }}
          />
        </div>
        <div>
          <Label htmlFor="manual-invoice">Invoice</Label>
          <Select
            id="manual-invoice"
            value={invoice}
            disabled={!student || invoices.isLoading || (invoices.data?.length ?? 0) === 0}
            onChange={(e) => chooseInvoice(e.target.value, invoices.data ?? [])}
          >
            <option value="">
              {!student
                ? "Choose the student first"
                : invoices.isLoading
                  ? "Loading invoices…"
                  : (invoices.data?.length ?? 0) === 0
                    ? "No invoices for this student"
                    : "Choose an invoice"}
            </option>
            {(invoices.data ?? []).map((row) => (
              <option key={row.id} value={row.id}>
                {invoiceLabel(row)}
              </option>
            ))}
          </Select>
          {selected ? (
            <p className="mt-2 text-sm text-ink/70">
              Balance <Money amount={moneyAmount(selected.outstanding_amount)} />
            </p>
          ) : null}
        </div>
        {invoices.error ? (
          <p className="text-sm text-danger-ink">
            {invoices.error instanceof Error
              ? invoices.error.message
              : "Failed to load invoices"}
          </p>
        ) : null}
        <div>
          <Label htmlFor="manual-amount">Amount</Label>
          <Input
            id="manual-amount"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            placeholder="0.00"
            style={{ fontFamily: "var(--font-mono)" }}
          />
        </div>
        <div>
          <Label htmlFor="manual-method">Method</Label>
          <Select
            id="manual-method"
            value={method}
            onChange={(e) => setMethod(e.target.value)}
          >
            <option value="cash">Cash</option>
            <option value="bank_transfer">Bank transfer</option>
          </Select>
        </div>
        <div>
          <Label htmlFor="manual-reference">Reference</Label>
          <Input
            id="manual-reference"
            value={reference}
            onChange={(e) => setReference(e.target.value)}
            placeholder="Receipt or teller number"
          />
        </div>
        {error ? <p className="text-sm text-danger-ink">{error}</p> : null}
        <Button
          disabled={save.isPending || !invoice || !amount}
          onClick={() => save.mutate()}
        >
          {save.isPending ? "Recording…" : "Record payment"}
        </Button>
      </CardBody>
    </Card>
    </div>
  );
}

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export default function ManualPaymentPage() {
  return (
    <div className="mx-auto max-w-xl space-y-6">
      <PageHeader
        title="Manual payment"
        description="Record cash or bank transfer against an invoice"
      />
      <Suspense
        fallback={
          <Card>
            <CardBody>
              <p className="text-sm text-ink/70">Loading…</p>
            </CardBody>
          </Card>
        }
      >
        <ManualPaymentForm />
      </Suspense>
    </div>
  );
}
