"use client";

import { FeeStructuresPanel } from "@/components/finance/FeeStructuresPanel";
import { PageHeader } from "@/components/ui";
import { useAppSession } from "@/lib/auth/use-app-session";
import { usePageTitle } from "@/lib/use-page-title";

/** Fee structures for admin and bursar: the same panel on both routes. */
export default function FeeStructuresPage() {
  const { schoolName } = useAppSession();
  usePageTitle("Fee structures", schoolName);
  return (
    <div className="space-y-6">
      <PageHeader
        title="Fee structures"
        description="Set what each class pays this term. Add a fee to many classes at once, and mark extras like uniform or bus fare optional."
      />
      <FeeStructuresPanel showHeading={false} />
    </div>
  );
}
