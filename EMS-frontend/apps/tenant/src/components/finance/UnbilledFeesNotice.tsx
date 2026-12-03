"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { financeApi } from "@/lib/api/finance";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

function plural(n: number, word: string) {
  return `${n} ${n === 1 ? word : `${word}s`}`;
}

/**
 * Fees some active students haven't been billed for yet this term, e.g. a
 * fee added after invoices were generated. Hidden when everything is billed.
 */
export function UnbilledFeesNotice({ termId }: { termId?: string }) {
  const financeBase = useFinanceBase();
  const unbilled = useQuery({
    queryKey: ["finance", "unbilled", termId ?? "current"],
    queryFn: () => financeApi.unbilledFees(termId),
  });
  const rows = unbilled.data?.results ?? [];
  if (rows.length === 0) return null;
  return (
    <div
      role="status"
      className="space-y-2 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-4 py-3 text-sm"
    >
      <p className="font-semibold">
        {rows.length === 1 ? "A fee is" : `${rows.length} fees are`} not on every student&apos;s bill yet
      </p>
      <ul className="space-y-0.5">
        {rows.map((r) => (
          <li key={r.fee_structure_id}>
            {r.name}
            <span className="text-ink/70">
              {" "}
              ({r.class_level_name ?? "all classes"}): {plural(r.students, "student")} not billed
            </span>
          </li>
        ))}
      </ul>
      <p className="text-ink/75">
        Generate invoices adds only what&apos;s missing; nobody is billed twice.{" "}
        <Link href={`${financeBase === "/bursar" ? "/bursar" : "/admin/finance"}/invoices/generate`} className="font-semibold underline">
          Generate now
        </Link>
      </p>
    </div>
  );
}
