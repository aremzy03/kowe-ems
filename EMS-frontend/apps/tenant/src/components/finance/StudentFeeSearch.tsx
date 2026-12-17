"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Card, CardBody, Input, Label } from "@/components/ui";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { formatApiError } from "@/lib/api/errors";
import { financeApi } from "@/lib/api/finance";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

/**
 * "What does this child owe?" — search any student by name or admission
 * number and open their fee history across terms (item 10f).
 */
export function StudentFeeSearch({ autoFocus = false }: { autoFocus?: boolean }) {
  const base = useFinanceBase();
  const [text, setText] = useState("");
  const search = useDebouncedValue(text.trim(), 300);
  const results = useQuery({
    queryKey: ["finance", "student-search", "all", search],
    queryFn: () => financeApi.searchStudents({ search, all_terms: "1" }),
    enabled: search.length >= 2,
  });
  const rows = results.data?.results ?? [];

  return (
    <Card>
      <CardBody className="space-y-2">
        <Label htmlFor="student-fee-search">Look up a student&apos;s fees</Label>
        <Input
          id="student-fee-search"
          type="search"
          placeholder="Name or admission number"
          value={text}
          autoFocus={autoFocus}
          autoComplete="off"
          onChange={(e) => setText(e.target.value)}
        />
        <div aria-live="polite" className="sr-only">
          {search.length >= 2 && results.isSuccess
            ? `${rows.length} ${rows.length === 1 ? "student" : "students"} found`
            : ""}
        </div>
        {search.length >= 2 ? (
          results.isLoading ? (
            <p className="text-sm text-ink/70">Searching…</p>
          ) : results.isError ? (
            <p role="alert" className="text-sm text-danger-ink">
              {formatApiError(results.error, "Could not search students")}
            </p>
          ) : rows.length === 0 ? (
            <p className="text-sm text-ink/70">No student matches “{search}”.</p>
          ) : (
            <ul className="divide-y divide-rule rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card">
              {rows.map((row) => (
                <li key={row.id}>
                  <Link
                    href={`${base}/students/${row.id}`}
                    className="flex flex-wrap items-baseline justify-between gap-x-3 px-3 py-2 text-sm hover:bg-ink/[0.03]"
                  >
                    <span className="font-semibold">{row.name}</span>
                    <span className="text-ink/70">
                      <span className="font-mono">{row.admission_number}</span>
                      {row.class_name ? ` · ${row.class_name}` : ""}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )
        ) : null}
      </CardBody>
    </Card>
  );
}
