"use client";

import Link from "next/link";
import { FeesOverview } from "@/components/finance/FeesOverview";
import { StudentFeeSearch } from "@/components/finance/StudentFeeSearch";
import { PageHeader } from "@/components/ui";
import { useAppSession } from "@/lib/auth/use-app-session";

export default function BursarHomePage() {
  const { displayName } = useAppSession();

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Welcome, ${displayName}`}
        description="Fee collection dashboard"
        actions={
          <Link href="/bursar/reports/collections" className="text-sm font-medium text-ink underline">
            Today&apos;s collections
          </Link>
        }
      />
      <StudentFeeSearch />
      <FeesOverview showUnbilled />
    </div>
  );
}
