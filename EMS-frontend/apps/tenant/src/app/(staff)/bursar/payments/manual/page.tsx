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
import { Modal } from "@/components/ui/client";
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

const AMOUNT_PATTERN = /^\d+(\.\d{1,2})?$/;

/** Why a typed amount can't be recorded, or null when it can. */
function amountProblem(value: string): string | null {
  const clean = cleanAmount(value);
  if (!clean) return null;
  if (!AMOUNT_PATTERN.test(clean)) return "Use numbers only, like 50000 or 50,000.50.";
  if (Number(clean) <= 0) return "The amount must be more than ₦0.";
  return null;
}

const METHOD_LABEL: Record<string, string> = { cash: "Cash", bank_transfer: "Bank transfer" };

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
  // The confirm step: nothing is recorded until the bursar checks it here.
  const [confirming, setConfirming] = useState(false);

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
  const problem = amountProblem(amount);
  const value = problem ? 0 : Number(cleanAmount(amount) || 0);
  const balance = moneyAmount(selected?.outstanding_amount);
  // More than the balance is allowed (a parent can overpay), but never silently.
  const over = selected && value > balance ? value - balance : 0;
  const canRecord = Boolean(invoice) && value > 0 && !problem;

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
      setConfirming(false);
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
            className="font-mono"
            inputMode="decimal"
            autoComplete="off"
            value={amount}
            aria-invalid={problem ? true : undefined}
            aria-describedby="manual-amount-note"
            onChange={(e) => setAmount(e.target.value)}
            placeholder="0.00"
          />
          <p id="manual-amount-note" className="mt-1.5 text-sm" aria-live="polite">
            {problem ? (
              <span className="text-danger-ink">{problem}</span>
            ) : value > 0 ? (
              <span className="text-ink/70">
                Recording <strong className="text-ink"><Money amount={value} /></strong>
                {over > 0 ? null : selected && value < balance ? ", part of the balance" : ""}
              </span>
            ) : null}
            {over > 0 ? (
              <span className="mt-1 block rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-2.5 py-1.5 text-ink">
                That is <Money amount={over} /> more than the balance. The extra becomes an overpayment
                to carry over or refund. Check the amount if the parent didn&apos;t mean to pay extra.
              </span>
            ) : null}
          </p>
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
        {error && !confirming ? (
          <p role="alert" className="text-sm text-danger-ink">
            {error}
          </p>
        ) : null}
        <Button
          disabled={save.isPending || !canRecord}
          onClick={() => {
            save.reset();
            setError(null);
            setConfirming(true);
          }}
        >
          Check and record
        </Button>
      </CardBody>
    </Card>

    <Modal
      open={confirming}
      onClose={() => !save.isPending && setConfirming(false)}
      title="Record this payment?"
      footer={
        <>
          <Button variant="secondary" size="sm" disabled={save.isPending} onClick={() => setConfirming(false)}>
            Go back
          </Button>
          <Button size="sm" disabled={save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? "Recording…" : <>Record <Money amount={value} /></>}
          </Button>
        </>
      }
    >
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        <dt className="text-ink/70">Amount</dt>
        <dd className="text-lg font-bold">
          <Money amount={value} />
        </dd>
        <dt className="text-ink/70">Student</dt>
        <dd>{selected ? studentLabel(selected) : (studentName ?? "")}</dd>
        <dt className="text-ink/70">Invoice</dt>
        <dd>{selected ? invoiceLabel(selected) : ""}</dd>
        <dt className="text-ink/70">Method</dt>
        <dd>{METHOD_LABEL[method] ?? method}</dd>
        {reference.trim() ? (
          <>
            <dt className="text-ink/70">Reference</dt>
            <dd className="font-mono">{reference.trim()}</dd>
          </>
        ) : null}
      </dl>
      {over > 0 ? (
        <p className="mt-3 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-3 py-2 text-sm">
          <Money amount={over} /> more than the balance: it becomes an overpayment.
        </p>
      ) : null}
      <p className="mt-3 text-sm text-ink/80">
        A receipt is issued straight away. Only a school admin can reverse it.
      </p>
      {error ? (
        <p role="alert" className="mt-3 text-sm text-danger-ink">
          {error}
        </p>
      ) : null}
    </Modal>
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
