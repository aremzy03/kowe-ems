"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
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
import { Modal } from "@/components/ui/client";
import {
  academicsApi,
  currentTerm,
  STUDENT_IMPORT_TEMPLATE,
  studentImportApi,
  type StudentImportResult,
} from "@/lib/api/academics";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";

const NO_ENROLL = "__none__";

function csvCell(value: string | null | undefined): string {
  const text = value ?? "";
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export default function StudentImportPage() {
  const queryClient = useQueryClient();
  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: () => academicsApi.terms.list() });
  const [termId, setTermId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const [skipInvalid, setSkipInvalid] = useState(false);
  const [createMissing, setCreateMissing] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [done, setDone] = useState<StudentImportResult | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (termId || !terms.data?.length) return;
    setTermId(currentTerm(terms.data)?.id ?? NO_ENROLL);
  }, [terms.data, termId]);

  const enrollTerm = termId && termId !== NO_ENROLL ? termId : undefined;

  const preview = useQuery({
    queryKey: [
      "academics", "student-import-preview",
      file?.name, file?.size, file?.lastModified, enrollTerm, createMissing,
    ],
    queryFn: () =>
      studentImportApi.run(file as File, { term: enrollTerm, dryRun: true, createMissing }),
    placeholderData: (previous) => previous,
    enabled: Boolean(file) && Boolean(termId),
    retry: false,
  });
  const plan = preview.data;

  const run = useMutation({
    mutationFn: () =>
      studentImportApi.run(file as File, { term: enrollTerm, dryRun: false, skipInvalid, createMissing }),
    onSuccess: (result) => {
      setConfirmOpen(false);
      setDone(result);
      void queryClient.invalidateQueries({ queryKey: ["academics"] });
    },
  });

  const rows = useMemo(
    () => (plan?.rows ?? []).filter((r) => !onlyProblems || r.status === "error" || r.warnings.length),
    [plan, onlyProblems],
  );

  function downloadTemplate() {
    downloadBlob(new Blob([STUDENT_IMPORT_TEMPLATE], { type: "text/csv" }), "kowe-students-template.csv");
  }

  function downloadCodes(result: StudentImportResult) {
    const header = "name,admission_number,class,arm,linking_code,guardian_phone,guardian_email";
    const lines = result.created.map((c) =>
      [c.name, c.admission_number, c.class_name, c.arm_name, c.linking_code, c.guardian_phone, c.guardian_email]
        .map(csvCell)
        .join(","),
    );
    downloadBlob(new Blob([[header, ...lines].join("\n")], { type: "text/csv" }), "linking-codes.csv");
  }

  function describeSetup(classes: string[], arms: { class_name: string; arm_name: string }[]) {
    const parts: string[] = [];
    if (classes.length) parts.push(`${classes.length} new ${classes.length === 1 ? "class" : "classes"}`);
    if (arms.length) parts.push(`${arms.length} new ${arms.length === 1 ? "arm" : "arms"}`);
    return parts.join(" and ");
  }

  function reset() {
    setFile(null);
    setDone(null);
    setSkipInvalid(false);
    setCreateMissing(false);
    if (inputRef.current) inputRef.current.value = "";
  }

  if (done) {
    return (
      <div className="space-y-6">
        <PageHeader title="Import students" description="Import finished." />
        <Card>
          <CardBody className="space-y-3">
            <p className="text-lg font-semibold" style={{ fontFamily: "var(--font-heading)" }}>
              {done.created.length} students added
              {done.term ? `, enrolled for ${done.term.session} · ${done.term.name} term where a class was given` : ""}.
            </p>
            {done.created_arms.length ? (
              <p className="text-sm text-ink/75">
                Also set up {describeSetup(done.created_classes, done.created_arms)}. Add subjects
                and form teachers for them under Academics.
              </p>
            ) : null}
            <p className="text-sm text-ink/75">
              Each student has a linking code for their parent. Download the list to share codes by
              class (by SMS, WhatsApp or on paper).
            </p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => downloadCodes(done)}>Download linking codes (CSV)</Button>
              <Link href="/admin/students"><Button size="sm" variant="secondary">View students</Button></Link>
              <Button size="sm" variant="ghost" onClick={reset}>Import another file</Button>
            </div>
          </CardBody>
        </Card>
        <Card>
          <CardBody className="p-0">
            <Table>
              <THead>
                <TR>
                  <TH>Student</TH>
                  <TH>Admission</TH>
                  <TH>Class</TH>
                  <TH>Linking code</TH>
                </TR>
              </THead>
              <TBody>
                {done.created.map((c) => (
                  <TR key={c.id}>
                    <TD>
                      <Link href={`/admin/students/${c.id}`} className="underline-offset-2 hover:underline">{c.name}</Link>
                    </TD>
                    <TD style={{ fontFamily: "var(--font-mono)" }}>{c.admission_number}</TD>
                    <TD>{c.class_name ? `${c.class_name} ${c.arm_name ?? ""}` : "Not enrolled"}</TD>
                    <TD style={{ fontFamily: "var(--font-mono)" }}>{c.linking_code ?? "—"}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </CardBody>
        </Card>
      </div>
    );
  }

  const missingArms = plan?.missing?.arms ?? [];
  const missingByClass = missingArms.reduce<Record<string, string[]>>((acc, a) => {
    (acc[a.class_name] ??= []).push(a.arm_name);
    return acc;
  }, {});

  const canImport =
    plan && !preview.isFetching && plan.totals.valid > 0 && (plan.totals.errors === 0 || skipInvalid);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Import students"
        description="Add many students at once from an Excel sheet (.xlsx) or a CSV file."
        actions={<Link href="/admin/students" className="text-sm font-medium underline">Back to students</Link>}
      />

      <Card>
        <CardHeader>
          <CardTitle>1. Prepare the file</CardTitle>
        </CardHeader>
        <CardBody className="space-y-3 text-sm">
          <p>
            Required columns: <b>first_name, last_name, admission_number, date_of_birth, gender</b>.
            Optional: admission_date, guardian_name, guardian_phone, guardian_email, relationship
            (mother / father / guardian; anything else, such as aunt, is saved as guardian), class, arm.
            A parent phone or email lets you send them their child&apos;s linking code later. Classes and arms
            the school hasn&apos;t set up yet can be created during the import. Dates can be <span style={{ fontFamily: "var(--font-mono)" }}>14/03/2014</span>{" "}
            (day first) or <span style={{ fontFamily: "var(--font-mono)" }}>2014-03-14</span>; gender
            can be M or F. In Excel, date cells and phone numbers that lost their leading 0 are
            read correctly; only the first sheet is used.
          </p>
          <Button size="sm" variant="secondary" onClick={downloadTemplate}>Download template</Button>
        </CardBody>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>2. Choose the file</CardTitle>
        </CardHeader>
        <CardBody className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label htmlFor="imp-term">Enrol into</Label>
            <Select id="imp-term" value={termId} onChange={(e) => setTermId(e.target.value)}>
              <option value={NO_ENROLL}>Don&apos;t enrol (add students only)</option>
              {(terms.data ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.session_name} · {t.name} term{t.is_active ? " (current)" : ""}
                </option>
              ))}
            </Select>
            <p className="mt-1 text-xs text-ink/70">
              Rows with a class (and arm) are enrolled into this term.
            </p>
          </div>
          <div>
            <Label htmlFor="imp-file">Excel or CSV file</Label>
            <input
              ref={inputRef}
              id="imp-file"
              type="file"
              accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="block w-full text-sm file:mr-3 file:rounded-[var(--radius-nb-sm)] file:border file:border-ink file:bg-paper-card file:px-3 file:py-1.5 file:text-sm file:font-semibold"
              onChange={(e) => {
                setSkipInvalid(false);
                setCreateMissing(false);
                setFile(e.target.files?.[0] ?? null);
              }}
            />
          </div>
        </CardBody>
      </Card>

      {preview.isFetching && !plan ? <p className="text-sm text-ink/70">Checking the file…</p> : null}
      {preview.isError ? (
        <p className="text-sm text-danger-ink">{formatApiError(preview.error, "Could not read the file")}</p>
      ) : null}

      {plan ? (
        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>3. Check and import</CardTitle>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} />
              Only rows with problems
            </label>
          </CardHeader>
          <CardBody className="space-y-3">
            <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
              {(
                [
                  ["Rows", plan.totals.rows],
                  ["Ready", plan.totals.valid],
                  ["With errors", plan.totals.errors],
                  ["Will be enrolled", plan.totals.will_enroll],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 p-2">
                  <p className="text-xs text-ink/70">{label}</p>
                  <p className="text-lg font-bold" style={{ fontFamily: "var(--font-mono)" }}>{value}</p>
                </div>
              ))}
            </div>
            {missingArms.length ? (
              <div className="space-y-2 rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 bg-paper-card p-3 text-sm">
                <p className="font-semibold">
                  This file uses {describeSetup(plan.missing.classes, missingArms).replace(/new /g, "")} the
                  school hasn&apos;t set up yet:
                </p>
                <ul className="flex flex-wrap gap-1.5">
                  {Object.entries(missingByClass).map(([cls, armNames]) => (
                    <li
                      key={cls}
                      className="rounded-[var(--radius-nb-sm)] border border-ink/30 px-2 py-0.5 text-xs"
                      style={{ fontFamily: "var(--font-mono)" }}
                    >
                      {cls} {armNames.join(", ")}
                      {plan.missing.classes.includes(cls) ? " (new class)" : ""}
                    </li>
                  ))}
                </ul>
                <label className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    className="mt-1"
                    checked={createMissing}
                    onChange={(e) => {
                      setSkipInvalid(false);
                      setCreateMissing(e.target.checked);
                    }}
                  />
                  <span>
                    Create these classes and arms during the import. Check the spelling first: a typo
                    such as &ldquo;JSS 2&rdquo; for &ldquo;JSS2&rdquo; would add a second class.
                  </span>
                </label>
              </div>
            ) : null}
            <div className="max-h-[28rem] overflow-auto rounded-[var(--radius-nb-sm)] border border-ink/20">
              <Table>
                <THead>
                  <TR>
                    <TH>Row</TH>
                    <TH>Student</TH>
                    <TH>Admission</TH>
                    <TH>Class</TH>
                    <TH>Check</TH>
                  </TR>
                </THead>
                <TBody>
                  {rows.map((r) => (
                    <TR key={r.row}>
                      <TD style={{ fontFamily: "var(--font-mono)" }}>{r.row}</TD>
                      <TD>{[r.first_name, r.last_name].filter(Boolean).join(" ") || "—"}</TD>
                      <TD style={{ fontFamily: "var(--font-mono)" }}>{r.admission_number || "—"}</TD>
                      <TD>{r.class_name ? `${r.class_name} ${r.arm_name ?? ""}` : "—"}</TD>
                      <TD className="text-sm">
                        {r.status === "error" ? (
                          <ul className="list-disc pl-4 text-danger-ink">
                            {r.errors.map((e) => <li key={e}>{e}</li>)}
                          </ul>
                        ) : (
                          <Badge variant="success">Ready</Badge>
                        )}
                        {r.warnings.map((w) => (
                          <p key={w} className="text-xs text-ink/70">{w}</p>
                        ))}
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
            {plan.totals.errors > 0 && plan.totals.valid > 0 ? (
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-1" checked={skipInvalid} onChange={(e) => setSkipInvalid(e.target.checked)} />
                <span>
                  Import the {plan.totals.valid} ready rows and skip the {plan.totals.errors} with errors.
                  Otherwise fix the file and choose it again.
                </span>
              </label>
            ) : null}
            <Button onClick={() => setConfirmOpen(true)} disabled={!canImport}>
              Import {plan.totals.valid} students
            </Button>
          </CardBody>
        </Card>
      ) : null}

      <Modal
        open={confirmOpen}
        onClose={() => !run.isPending && setConfirmOpen(false)}
        title="Import students"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmOpen(false)} disabled={run.isPending}>Cancel</Button>
            <Button onClick={() => run.mutate()} disabled={run.isPending}>
              {run.isPending ? "Importing…" : "Import"}
            </Button>
          </>
        }
      >
        {plan ? (
          <div className="space-y-2 text-sm">
            <p>
              Add <b>{plan.totals.valid}</b> students
              {plan.term && plan.totals.will_enroll
                ? ` and enrol ${plan.totals.will_enroll} of them for ${plan.term.session} · ${plan.term.name} term`
                : ""}
              .
            </p>
            {createMissing && missingArms.length ? (
              <p>
                Also create{" "}
                {Object.entries(missingByClass)
                  .map(([cls, armNames]) => `${cls} ${armNames.join(", ")}`)
                  .join("; ")}
                {" "}(only those used by the rows being imported).
              </p>
            ) : null}
            {skipInvalid && plan.totals.errors ? (
              <p className="text-ink/70">{plan.totals.errors} rows with errors will be skipped.</p>
            ) : null}
            <p className="text-ink/70">All rows are added together or not at all.</p>
            {run.isError ? <p className="text-danger-ink">{formatApiError(run.error, "Import failed")}</p> : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
