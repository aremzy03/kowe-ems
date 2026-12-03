"use client";

import Link from "next/link";
import { FeesOverview } from "@/components/finance/FeesOverview";
import { FeeStructuresPanel } from "@/components/finance/FeeStructuresPanel";
import { PageHeader } from "@/components/ui";

export default function AdminFeesPage() {
  return (
    <div className="space-y-8">
      <PageHeader
        title="Fees"
        description="Collections overview and fee structures"
        actions={
          <Link href="/admin/finance/reports/collections" className="text-sm font-medium text-ink underline">
            Collections by date
          </Link>
        }
      />
      <section className="space-y-3">
        <h2 className="text-lg font-bold tracking-tight" style={{ fontFamily: "var(--font-heading)" }}>
          Collections
        </h2>
        <FeesOverview />
      </section>
      <FeeStructuresPanel />
    </div>
  );
}
