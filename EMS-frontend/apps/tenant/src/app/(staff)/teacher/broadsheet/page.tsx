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
import { SearchPicker } from "@/components/ui/client";
import { cn } from "@/lib/cn";

type BroadsheetColumn = {
  key: string;
  kind?: string;
  label?: string;
  subject?: string;
  subject_name?: string;
};

/** Runs of neighbouring columns that share a subject, for the header's top row. */
function subjectGroups(columns: BroadsheetColumn[]) {
  const groups: { key: string; name: string; span: number }[] = [];
  for (const col of columns) {
    const id = col.subject ?? col.subject_name ?? col.key;
    const last = groups[groups.length - 1];
    if (last && last.key === id) last.span += 1;
    else groups.push({ key: id, name: col.subject_name ?? "", span: 1 });
  }
  return groups;
}

type BroadsheetRow = {
  student?: string;
  student_name?: string;
  admission_number?: string;
  cells?: Record<string, string | number | null | undefined>;
  overall_average?: string | null;
  class_position?: number | null;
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
  computed_at?: string | null;
};

function ordinal(n: number): string {
  const tens = n % 100;
  if (tens >= 11 && tens <= 13) return `${n}th`;
  return `${n}${({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th"}`;
}

function recomputedLabel(iso: string | null | undefined): string {
  if (!iso) return "Averages and positions haven't been worked out yet.";
  const when = new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
  return `Averages and positions last worked out ${when}.`;
}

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
  const [done, setDone] = useState(false);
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
    onMutate: () => setDone(false),
    onSuccess: () => {
      setError(null);
      setDone(true);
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
              <SearchPicker
                id="bs-class"
                value={selected?.key ?? ""}
                onChange={(next) => {
                  setPicked(next);
                  setSubject("");
                  setDone(false);
                  setError(null);
                }}
                disabled={options.length === 1}
                options={options.map((c) => ({ id: c.key, label: teacherClassLabel(c) }))}
                placeholder="Type a class, e.g. JSS1 A"
              />
            </div>
            {selected && selected.subjects.length > 0 && (selected.isFormClass || selected.subjects.length > 1) ? (
              <div>
                <Label htmlFor="bs-subject">Subject</Label>
                <SearchPicker
                  id="bs-subject"
                  value={subject}
                  onChange={(next) => {
                    setSubject(next);
                    setError(null);
                  }}
                  allLabel={selected.isFormClass ? "All subjects" : "All my subjects"}
                  options={selected.subjects.map((s) => ({ id: s.id, label: s.name }))}
                  placeholder="Type a subject"
                />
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
          <p className="text-xs text-ink/70">
            {payload?.is_published
              ? "Results for this class are published, so they can't be recomputed."
              : "Recompute works out averages and positions for the whole class."}
          </p>
          {done ? (
            <p role="status" className="text-sm font-medium text-success-ink">
              Averages and positions updated.
            </p>
          ) : null}
        </div>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {error}
        </p>
      ) : null}

      {!selected ? null : sheet.isLoading ? (
        <p className="text-sm text-ink/70">Loading broadsheet…</p>
      ) : sheet.error ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(sheet.error, "Could not load the broadsheet")}
        </p>
      ) : rows.length === 0 ? (
        <EmptyState headline="No students" body="No students are enrolled in this class for the term." />
      ) : columns.length === 0 ? (
        <EmptyState headline="No scheme yet" body="This class has no assessment components for the term." />
      ) : (
        <Card>
          <CardBody className="space-y-3 p-0 pt-3">
            <p className="px-4 text-sm text-ink/70">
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
                  <TH rowSpan={2} className={`${STICKY} bg-kraft align-bottom`}>
                    Student
                  </TH>
                  {subjectGroups(columns).map((group) => (
                    <TH
                      key={group.key}
                      colSpan={group.span}
                      scope="colgroup"
                      className="border-l border-rule text-center"
                    >
                      {group.name}
                    </TH>
                  ))}
                  <TH rowSpan={2} className="border-l border-rule text-right align-bottom">
                    Average
                  </TH>
                  <TH rowSpan={2} className="text-right align-bottom">
                    Position
                  </TH>
                </TR>
                <TR>
                  {columns.map((col, index) => (
                    <TH
                      key={col.key}
                      scope="col"
                      className={cn(
                        "text-right",
                        col.kind !== "subject_total" && "font-normal",
                        (index === 0 || columns[index - 1].subject !== col.subject) && "border-l border-rule",
                      )}
                    >
                      {col.kind === "subject_total" ? "Total" : (col.label ?? col.key)}
                      {col.subject_name ? <span className="sr-only">, {col.subject_name}</span> : null}
                    </TH>
                  ))}
                </TR>
              </THead>
              <TBody>
                {rows.map((row) => (
                  <TR key={row.student ?? row.admission_number}>
                    <TD className={`${STICKY} min-w-36 font-medium`}>
                      <span className="block whitespace-nowrap">{row.student_name ?? "—"}</span>
                      <span className="block text-xs font-normal text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                        {row.admission_number}
                      </span>
                    </TD>
                    {columns.map((col, index) => (
                      <TD
                        key={col.key}
                        className={cn(
                          "whitespace-nowrap text-right",
                          col.kind === "subject_total" && "font-semibold",
                          (index === 0 || columns[index - 1].subject !== col.subject) && "border-l border-rule",
                        )}
                        style={{ fontFamily: "var(--font-mono)" }}
                      >
                        {cellValue(row.cells?.[col.key])}
                      </TD>
                    ))}
                    <TD className="whitespace-nowrap border-l border-rule text-right font-semibold" style={{ fontFamily: "var(--font-mono)" }}>
                      {cellValue(row.overall_average)}
                    </TD>
                    <TD className="whitespace-nowrap text-right font-semibold" style={{ fontFamily: "var(--font-mono)" }}>
                      {row.class_position ? ordinal(row.class_position) : "—"}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
            <p className="px-4 pb-3 text-xs text-ink/70">
              {payload?.stale_hint ? `${payload.stale_hint} ` : ""}
              Average covers every assessed subject; Position is the place in the class.{" "}
              {recomputedLabel(payload?.computed_at)}
            </p>
          </CardBody>
        </Card>
      )}
    </div>
  );
}
