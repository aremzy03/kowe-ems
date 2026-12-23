"use client";

import Link from "next/link";
import { useMemo, useRef, useState } from "react";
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
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Textarea,
} from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import {
  STAFF_IMPORT_TEMPLATE,
  staffImportApi,
  type StaffImportResult,
  type StaffImportRow,
} from "@/lib/api/memberships";

const ACTION_BADGE: Record<StaffImportRow["action"], { label: string; variant: "success" | "info" | "default" | "danger" }> = {
  invite: { label: "Invite", variant: "success" },
  assign: { label: "Give classes", variant: "info" },
  skip: { label: "No change", variant: "default" },
  error: { label: "Fix", variant: "danger" },
};

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

/** "Form teacher of JSS1 A" then each subject and class. */
function ClassesCell({ row }: { row: StaffImportRow }) {
  if (!row.form_class && !row.subjects.length) return <span className="text-ink/70">—</span>;
  return (
    <ul className="space-y-0.5 text-sm">
      {row.form_class ? <li>Form teacher of {row.form_class}</li> : null}
      {row.subjects.map((s) => (
        <li key={`${s.subject}-${s.class_name}`}>
          {s.subject} <span className="text-ink/70">in {s.class_name}</span>
        </li>
      ))}
    </ul>
  );
}

function NewSubjects({ subjects, done = false }: { subjects: StaffImportResult["new_subjects"]; done?: boolean }) {
  if (!subjects.length) return null;
  return (
    <div className="rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 bg-wash-info px-3 py-2 text-sm">
      <p className="font-semibold">
        {done ? `${plural(subjects.length, "new subject")} added:` : `${plural(subjects.length, "new subject")} will be added:`}
      </p>
      <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
        {subjects.map((s) => (
          <li key={s.code}>
            {s.name}{" "}
            <span className="text-xs text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
              {s.code}
            </span>
          </li>
        ))}
      </ul>
      {done ? null : (
        <p className="mt-1 text-ink/70">
          You can rename them or change their codes on the Academics page later.
        </p>
      )}
    </div>
  );
}

export default function StaffImportPage() {
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"file" | "paste">("file");
  const [file, setFile] = useState<File | null>(null);
  const [draft, setDraft] = useState("");
  // Pasted rows are checked when the admin asks, not on every keystroke.
  const [pasted, setPasted] = useState("");
  const [onlyProblems, setOnlyProblems] = useState(false);
  const [skipInvalid, setSkipInvalid] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [done, setDone] = useState<StaffImportResult | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const source = mode === "file" ? (file ? { file } : null) : pasted ? { text: pasted } : null;

  const preview = useQuery({
    queryKey: ["memberships", "staff-import-preview", mode, file?.name, file?.size, file?.lastModified, pasted],
    queryFn: () => staffImportApi.run(source!, { dryRun: true }),
    placeholderData: (previous) => previous,
    enabled: Boolean(source),
    retry: false,
  });
  const plan = source ? preview.data : undefined;

  const run = useMutation({
    mutationFn: () => staffImportApi.run(source!, { dryRun: false, skipInvalid }),
    onSuccess: (result) => {
      setConfirmOpen(false);
      setDone(result);
      void queryClient.invalidateQueries({ queryKey: ["memberships"] });
      void queryClient.invalidateQueries({ queryKey: ["academics"] });
    },
  });

  const rows = useMemo(
    () => (plan?.rows ?? []).filter((r) => !onlyProblems || r.action === "error" || r.warnings.length),
    [plan, onlyProblems],
  );

  function reset() {
    setFile(null);
    setDraft("");
    setPasted("");
    setDone(null);
    setSkipInvalid(false);
    if (inputRef.current) inputRef.current.value = "";
  }

  if (done) {
    const sent = done.invites.length - done.email_failures.length;
    return (
      <div className="space-y-6">
        <PageHeader title="Import staff" description="Import finished." />
        <Card>
          <CardBody className="space-y-3">
            <p className="text-lg font-semibold" style={{ fontFamily: "var(--font-heading)" }}>
              {plural(sent, "invite")} sent
              {done.totals.assign ? `, ${plural(done.totals.assign, "teacher")} given classes` : ""}.
            </p>
            <p className="text-sm text-ink/75">
              Each person gets their own link by email. A teacher&apos;s classes are assigned when they accept.
              Invites last 7 days; you can resend them from the Staff page.
            </p>
            <NewSubjects subjects={done.new_subjects} done />
            {done.email_failures.length ? (
              <div className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-3 py-2 text-sm">
                <p className="font-semibold">
                  {plural(done.email_failures.length, "email")} couldn&apos;t be sent:
                </p>
                <p style={{ fontFamily: "var(--font-mono)" }}>{done.email_failures.join(", ")}</p>
                <p>The invites were made. Check the addresses, then use Resend on the Staff page.</p>
              </div>
            ) : null}
            <div className="flex flex-wrap gap-2">
              <Link href="/admin/staff">
                <Button size="sm">View staff and invites</Button>
              </Link>
              <Button size="sm" variant="ghost" onClick={reset}>
                Import more staff
              </Button>
            </div>
          </CardBody>
        </Card>
      </div>
    );
  }

  const ready = plan ? plan.totals.invite + plan.totals.assign : 0;
  const canImport = plan && !preview.isFetching && ready > 0 && (plan.totals.errors === 0 || skipInvalid);
  const buttonLabel = plan
    ? [plan.totals.invite ? `send ${plural(plan.totals.invite, "invite")}` : "", plan.totals.assign ? `give ${plural(plan.totals.assign, "teacher")} classes` : ""]
        .filter(Boolean)
        .join(" and ")
    : "";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Import staff"
        description="Invite teachers and bursars from a list, and set each teacher's form class and subjects in the same step."
        actions={
          <Link href="/admin/staff" className="text-sm font-medium underline">
            Back to staff
          </Link>
        }
      />

      <Card>
        <CardHeader>
          <CardTitle>1. Prepare the list</CardTitle>
        </CardHeader>
        <CardBody className="space-y-3 text-sm">
          <p>
            One row per person. Required: <b>email</b> and <b>role</b> (teacher or bursar). Optional:{" "}
            <b>name</b>, <b>form_class</b> and <b>subjects</b>.
          </p>
          <ul className="list-disc space-y-1 pl-5">
            <li>
              Write a form class as the class and arm:{" "}
              <span style={{ fontFamily: "var(--font-mono)" }}>JSS1 A</span>.
            </li>
            <li>
              Write subjects as subject, colon, then classes; separate subjects with a semicolon:{" "}
              <span style={{ fontFamily: "var(--font-mono)" }}>Mathematics: JSS1 A, JSS1 B; English: JSS2 A</span>.
              Subjects the school doesn&apos;t have yet are added for you.
            </li>
            <li>
              Classes are for the current term. Teachers already on staff get theirs straight away, so you can
              reuse the sheet each term.
            </li>
            <li>Admins aren&apos;t imported. Invite them one at a time from the Staff page.</li>
          </ul>
          <Button
            size="sm"
            variant="secondary"
            onClick={() =>
              downloadBlob(new Blob([STAFF_IMPORT_TEMPLATE], { type: "text/csv" }), "kowe-staff-template.csv")
            }
          >
            Download template
          </Button>
        </CardBody>
      </Card>

      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>2. Add the list</CardTitle>
          <div className="flex gap-2" role="group" aria-label="How to add the list">
            <Button size="sm" variant={mode === "file" ? "primary" : "ghost"} aria-pressed={mode === "file"} onClick={() => setMode("file")}>
              Upload a file
            </Button>
            <Button size="sm" variant={mode === "paste" ? "primary" : "ghost"} aria-pressed={mode === "paste"} onClick={() => setMode("paste")}>
              Paste rows
            </Button>
          </div>
        </CardHeader>
        <CardBody>
          {mode === "file" ? (
            <div>
              <Label htmlFor="staff-imp-file">Excel or CSV file</Label>
              <input
                ref={inputRef}
                id="staff-imp-file"
                type="file"
                accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                className="block w-full text-sm file:mr-3 file:rounded-[var(--radius-nb-sm)] file:border file:border-ink file:bg-paper-card file:px-3 file:py-1.5 file:text-sm file:font-semibold"
                onChange={(e) => {
                  setSkipInvalid(false);
                  setFile(e.target.files?.[0] ?? null);
                }}
              />
              <p className="mt-1 text-xs text-ink/70">Only the first sheet of an Excel file is read.</p>
            </div>
          ) : (
            <div className="space-y-2">
              <Label htmlFor="staff-imp-text">Rows, with the header row first</Label>
              <Textarea
                id="staff-imp-text"
                rows={7}
                value={draft}
                placeholder={"name\temail\trole\tform_class\tsubjects\nAda Obi\tada.obi@example.com\tteacher\tJSS1 A\tMathematics: JSS1 A, JSS1 B"}
                onChange={(e) => setDraft(e.target.value)}
                style={{ fontFamily: "var(--font-mono)" }}
              />
              <p className="text-xs text-ink/70">Copy the cells from Excel or Google Sheets and paste them here.</p>
              <Button
                size="sm"
                variant="secondary"
                disabled={!draft.trim() || draft.trim() === pasted}
                onClick={() => {
                  setSkipInvalid(false);
                  setPasted(draft.trim());
                }}
              >
                Check rows
              </Button>
            </div>
          )}
        </CardBody>
      </Card>

      {preview.isFetching && !plan ? <p className="text-sm text-ink/70">Checking the list…</p> : null}
      {source && preview.isError ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(preview.error, "Could not read the list")}
        </p>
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
            <p className="text-sm text-ink/75">
              {plan.term
                ? `Classes are for ${plan.term.session} · ${plan.term.name} term.`
                : "There is no current term, so rows with classes can't be imported yet."}
            </p>
            <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
              {(
                [
                  ["New invites", plan.totals.invite],
                  ["Teachers given classes", plan.totals.assign],
                  ["No change", plan.totals.skip],
                  ["With errors", plan.totals.errors],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 p-2">
                  <p className="text-xs text-ink/70">{label}</p>
                  <p className="text-lg font-bold" style={{ fontFamily: "var(--font-mono)" }}>
                    {value}
                  </p>
                </div>
              ))}
            </div>
            <NewSubjects subjects={plan.new_subjects} />
            <div className="max-h-[32rem] overflow-auto rounded-[var(--radius-nb-sm)] border border-ink/20">
              <Table>
                <THead>
                  <TR>
                    <TH>Row</TH>
                    <TH>Person</TH>
                    <TH>Role</TH>
                    <TH>Classes</TH>
                    <TH>Check</TH>
                  </TR>
                </THead>
                <TBody>
                  {rows.map((r) => (
                    <TR key={r.row}>
                      <TD style={{ fontFamily: "var(--font-mono)" }}>{r.row}</TD>
                      <TD>
                        <span className="block font-medium">{r.name || "—"}</span>
                        <span className="block text-xs text-ink/70">{r.email || "No email"}</span>
                      </TD>
                      <TD className="capitalize">{r.role || "—"}</TD>
                      <TD>
                        <ClassesCell row={r} />
                      </TD>
                      <TD className="min-w-56 text-sm">
                        <Badge variant={ACTION_BADGE[r.action].variant}>{ACTION_BADGE[r.action].label}</Badge>
                        {r.errors.length ? (
                          <ul className="mt-1 list-disc pl-4 text-danger-ink">
                            {r.errors.map((e) => (
                              <li key={e}>{e}</li>
                            ))}
                          </ul>
                        ) : null}
                        {r.warnings.map((w) => (
                          <p key={w} className="mt-1 text-xs text-ink/70">
                            {w}
                          </p>
                        ))}
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
            {plan.totals.errors > 0 && ready > 0 ? (
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-1" checked={skipInvalid} onChange={(e) => setSkipInvalid(e.target.checked)} />
                <span>
                  Go ahead with the {plural(ready, "ready row")} and skip the {plural(plan.totals.errors, "row")} with
                  errors. Otherwise fix the list and check it again.
                </span>
              </label>
            ) : null}
            <Button onClick={() => setConfirmOpen(true)} disabled={!canImport}>
              {ready ? buttonLabel.charAt(0).toUpperCase() + buttonLabel.slice(1) : "Nothing to import"}
            </Button>
          </CardBody>
        </Card>
      ) : null}

      <Modal
        open={confirmOpen}
        onClose={() => !run.isPending && setConfirmOpen(false)}
        title="Import staff"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmOpen(false)} disabled={run.isPending}>
              Cancel
            </Button>
            <Button onClick={() => run.mutate()} disabled={run.isPending}>
              {run.isPending ? "Importing…" : "Import"}
            </Button>
          </>
        }
      >
        {plan ? (
          <div className="space-y-2 text-sm">
            {plan.totals.invite ? (
              <p>
                Email <b>{plural(plan.totals.invite, "invite")}</b>. Each person gets their own link, valid for 7
                days.
              </p>
            ) : null}
            {plan.totals.assign ? (
              <p>
                Give <b>{plural(plan.totals.assign, "teacher")}</b> already on staff their classes now.
              </p>
            ) : null}
            {plan.new_subjects.length ? (
              <p>
                Add <b>{plural(plan.new_subjects.length, "new subject")}</b>:{" "}
                {plan.new_subjects.map((s) => s.name).join(", ")}.
              </p>
            ) : null}
            {skipInvalid && plan.totals.errors ? (
              <p className="text-ink/70">{plural(plan.totals.errors, "row")} with errors will be skipped.</p>
            ) : null}
            {run.isError ? (
              <p role="alert" className="text-danger-ink">
                {formatApiError(run.error, "Import failed")}
              </p>
            ) : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
