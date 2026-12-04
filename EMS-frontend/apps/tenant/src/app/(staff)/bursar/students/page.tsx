"use client";

import { StudentFeeSearch } from "@/components/finance/StudentFeeSearch";
import { PageHeader } from "@/components/ui";

export default function StudentFeeLookupPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Student fees"
        description="Search a name or admission number to see every invoice, payment and receipt for that student."
      />
      <StudentFeeSearch autoFocus />
    </div>
  );
}
