"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, Money } from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { financeApi } from "@/lib/api/finance";
import { ResolveOverpaymentModal } from "./ResolveOverpaymentModal";

/**
 * Invoices in any term still paid above their total, each with "Resolve"
 * (carry over or refund). Hidden when there are none (item 10d).
 */
export function OverpaymentsPanel({ invoiceHrefBase }: { invoiceHrefBase: string }) {
  const list = useQuery({
    queryKey: ["finance", "overpayments"],
    queryFn: () => financeApi.overpayments(),
  });
  const [open, setOpen] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const rows = list.data?.results ?? [];

  return (
    <>
      {rows.length > 0 ? (
        <section id="overpaid" aria-labelledby="overpaid-heading" className="space-y-2 scroll-mt-6">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 id="overpaid-heading" className="font-bold" style={{ fontFamily: "var(--font-heading)" }}>
              Overpaid invoices
            </h3>
            <p className="text-sm text-ink/75">
              {rows.length} {rows.length === 1 ? "invoice" : "invoices"} ·{" "}
              <Money amount={Number(list.data?.total ?? 0)} /> to carry over or refund
            </p>
          </div>
          <p className="text-sm text-ink/70">
            These families paid more than the invoice. Move the extra to the student&apos;s next bill or
            record the refund.
          </p>
          <Card className="overflow-hidden">
            <ul className="divide-y divide-rule">
              {rows.map((row) => (
                <li
                  key={row.invoice_id}
                  className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3"
                >
                  <span className="min-w-0">
                    <Link href={`${invoiceHrefBase}/${row.invoice_id}`} className="font-semibold underline-offset-2 hover:underline">
                      {row.student_name}
                    </Link>{" "}
                    <span className="text-sm text-ink/65" style={{ fontFamily: "var(--font-mono)" }}>
                      {row.admission_number}
                    </span>
                    <span className="block text-sm text-ink/65">
                      {row.term_name}
                      {row.class_level_name ? ` · ${row.class_level_name}` : ""}
                    </span>
                  </span>
                  <span className="flex items-center gap-3 text-sm">
                    <strong className="text-accent-2-ink">
                      <Money amount={Number(row.overpaid_amount)} /> over
                    </strong>
                    <Button size="sm" variant="secondary" onClick={() => setOpen(row.invoice_id)}>
                      Resolve
                    </Button>
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        </section>
      ) : null}
      <ResolveOverpaymentModal
        invoiceId={open}
        onClose={() => setOpen(null)}
        onDone={(message) => {
          setOpen(null);
          setToast(message);
        }}
      />
      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </>
  );
}
