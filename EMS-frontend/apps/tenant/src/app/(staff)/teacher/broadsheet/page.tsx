"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  EmptyState,
  Label,
  PageHeader,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { academicsApi } from "@/lib/api/academics";
import { assessmentApi } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { teacherClasses, teacherClassLabel } from "@/lib/teacher/classes";

type BroadsheetColumn = {
  key: string;
  kind?: string;
  label?: string;
  subject_name?: string;
};

type BroadsheetRow = {
  student?: string;
  student_name?: string;
  admission_number?: string;
  cells?: Record<string, string | number | null | undefined>;
};

type BroadsheetPayload = {
  class_level_name?: string;
  arm_name?: string;
  term_name?: string;
  columns?: BroadsheetColumn[];
  rows?: BroadsheetRow[];
  student_count?: number;
  is_published?: boolean;
  stale_hint?: string;
};

function cellValue(value: string | number | null | undefined): string {
  if (value == null || value === "") return "—";
  return String(value);
}

/** Sticky first column so names stay put while scores scroll (item 11h). */
const STICKY = "sticky left-0 z-10 bg-paper-card";

export default function TeacherBroadsheetPage() {
  const assignments = useQuery({
    queryKey: ["academics", "my-assignments"],
    queryFn: () => academicsApi.myAssignments(),
  });
  const formClasses = useQuery({
    queryKey: ["academics", "my-classes"],
    queryFn: () => academicsApi.myClasses(),
  });
  const options = useMemo(
    () => teacherClasses(assignments.data, formClasses.data),
    [assignments.data, formClasses.data],
  );
  const [picked, setPicked] = useState("");
  const [subject, setSubject] = useState("");
  const [error, setError] = useState<string | null>(null);
  const selected = options.find((c) => c.key === picked) ?? options[0];

  const sheet = useQuery({
    queryKey: ["assessment", "broadsheet", selected?.key, subject],
    queryFn: () =>
      assessmentApi.broadsheet({
        class_level: selected!.class_level,
        arm: selected!.arm,
        term: selected!.term,
        subject: subject || undefined,
      }) as Promise<BroadsheetPayload>,
    enabled: Boolean(selected),
  });

  const recompute = useMutation({
    mutationFn: () =>
      assessmentApi.recompute({
        class_level: selected!.class_level,
        arm: selected!.arm,
        term: selected!.term,
      }),
    onSuccess: () => {
      setError(null);
      void sheet.refetch();
    },
    onError: (err) => setError(formatApiError(err, "Recompute failed")),
  });

  const loading = assignments.isLoading || formClasses.isLoading;
  const payload = sheet.data;
  const columns = payload?.columns ?? [];
  const rows = payload?.rows ?? [];

  return (
    <div className="space-y-6">
      <PageHeader title="Broadsheet" description="Every score for a class you teach, with live subject totals." />

      {loading ? (
        <p className="text-sm text-ink/70">Loading your classes…</p>
      ) : options.length === 0 ? (
        <EmptyState
          headline="No classes yet"
          body="When an admin assigns you a subject or a form class, its broadsheet shows up here."
        />
      ) : (
        <Card>
          <CardBody className="grid gap-3 sm:grid-cols-2">
            <div>
              <Label htmlFor="bs-class">Class</Label>
              <Select
                id="bs-class"
                value={selected?.key ?? ""}
                onChange={(e) => {
                  setPicked(e.target.value);
                  setSubject("");
                }}
                disabled={options.length === 1}
              >
                {options.map((c) => (
                  <option key={c.key} value={c.key}>
                    {teacherClassLabel(c)}
                  </option>
                ))}
              </Select>
            </div>
            {selected && selected.subjects.length > 0 && (selected.isFormClass || selected.subjects.length > 1) ? (
              <div>
                <Label htmlFor="bs-subject">Subject</Label>
                <Select id="bs-subject" value={subject} onChange={(e) => setSubject(e.target.value)}>
                  <option value="">{selected.isFormClass ? "All subjects" : "All my subjects"}</option>
                  {selected.subjects.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </Select>
              </div>
            ) : null}
          </CardBody>
        </Card>
      )}

      {selected ? (
        <div className="flex flex-wrap items-center gap-3">
          <Button
            size="sm"
            disabled={recompute.isPending || Boolean(payload?.is_published)}
            onClick={() => recompute.mutate()}
          >
            {recompute.isPending ? "Recomputing…" : "Recompute"}
          </Button>
          <p className="text-xs text-ink/65">
            {payload?.is_published
              ? "Results for this class are published, so they can't be recomputed."
              : "Recompute works out averages and positions for the whole class."}
          </p>
        </div>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      ) : null}

      {!selected ? null : sheet.isLoading ? (
        <p className="text-sm text-ink/70">Loading broadsheet…</p>
      ) : sheet.error ? (
        <p role="alert" className="text-sm text-danger">
          {formatApiError(sheet.error, "Could not load the broadsheet")}
        </p>
      ) : rows.length === 0 ? (
        <EmptyState headline="No students" body="No students are enrolled in this class for the term." />
      ) : columns.length === 0 ? (
        <EmptyState headline="No scheme yet" body="This class has no assessment components for the term." />
      ) : (
        <Card>
          <CardBody className="space-y-3 p-0 pt-3">
            <p className="px-4 text-sm text-ink/65">
              {[
                [payload?.class_level_name, payload?.arm_name].filter(Boolean).join(" "),
                payload?.term_name,
                `${payload?.student_count ?? rows.length} students`,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
            <Table bare>
              <THead>
                <TR>
                  <TH className={`${STICKY} bg-kraft`}>Student</TH>
                  {columns.map((col) => (
                    <TH
                      key={col.key}
                      title={col.subject_name}
                      className={col.kind === "subject_total" ? "text-right" : "text-right font-normal"}
                    >
                      {col.label ?? col.key}
                    </TH>
                  ))}
                </TR>
              </THead>
              <TBody>
                {rows.map((row) => (
                  <TR key={row.student ?? row.admission_number}>
                    <TD className={`${STICKY} min-w-36 font-medium`}>
                      <span className="block whitespace-nowrap">{row.student_name ?? "—"}</span>
                      <span className="block text-xs font-normal text-ink/60" style={{ fontFamily: "var(--font-mono)" }}>
                        {row.admission_number}
                      </span>
                    </TD>
                    {columns.map((col) => (
                      <TD
                        key={col.key}
                        className={`whitespace-nowrap text-right ${col.kind === "subject_total" ? "font-semibold" : ""}`}
                        style={{ fontFamily: "var(--font-mono)" }}
                      >
                        {cellValue(row.cells?.[col.key])}
                      </TD>
                    ))}
                  </TR>
                ))}
              </TBody>
            </Table>
            {payload?.stale_hint ? <p className="px-4 pb-3 text-xs text-ink/60">{payload.stale_hint}</p> : null}
          </CardBody>
        </Card>
      )}
    </div>
  );
}
