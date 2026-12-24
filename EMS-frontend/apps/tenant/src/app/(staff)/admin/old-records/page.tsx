"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { DeleteRecordsButton } from "@/components/academics/DeleteRecordsButton";
import { Card, CardBody, CardHeader, CardTitle, Label, PageHeader, Select } from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { academicsApi } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { termLabel, termsInOrder } from "@/lib/terms";

export default function OldRecordsPage() {
  const [termId, setTermId] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: () => academicsApi.terms.list() });
  const past = termsInOrder(terms.data ?? []).filter((t) => !t.is_active).reverse();
  const term = past.find((t) => t.id === termId);

  return (
    <div className="max-w-3xl space-y-6">
      <PageHeader
        title="Old records"
        description="Your school decides how long to keep attendance, remarks and parent contacts. Kowe never deletes them on its own while you use it."
      />

      <Card>
        <CardHeader>
          <CardTitle as="h2">Attendance and remarks</CardTitle>
        </CardHeader>
        <CardBody className="space-y-4">
          <div className="max-w-sm">
            <Label htmlFor="old-term">Past term</Label>
            <Select id="old-term" value={termId} onChange={(e) => setTermId(e.target.value)}>
              <option value="">Choose a term</option>
              {past.map((t) => (
                <option key={t.id} value={t.id}>
                  {termLabel(t)}
                </option>
              ))}
            </Select>
            {terms.isError ? (
              <p role="alert" className="mt-1 text-sm text-danger-ink">
                {formatApiError(terms.error, "Could not load terms")}
              </p>
            ) : terms.isSuccess && past.length === 0 ? (
              <p className="mt-1 text-sm text-ink/70">No past terms yet.</p>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-3">
            {(["attendance", "remarks"] as const).map((what) => (
              <DeleteRecordsButton
                key={what}
                what={what}
                scope={{ term: termId }}
                where={term ? `from ${termLabel(term)}` : ""}
                disabled={!term}
                onDone={setToast}
              />
            ))}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle as="h2">Parents of students who left</CardTitle>
        </CardHeader>
        <CardBody className="space-y-4">
          <p className="text-sm text-ink/80">
            Names, phone numbers and emails of parents whose children have all graduated or withdrawn.
          </p>
          <DeleteRecordsButton what="contacts" scope={{}} where="of students who left" onDone={setToast} />
        </CardBody>
      </Card>

      <p className="text-sm text-ink/70">
        To delete one student or their records, open the student&apos;s page. Payment records are kept for six years.
      </p>
      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
