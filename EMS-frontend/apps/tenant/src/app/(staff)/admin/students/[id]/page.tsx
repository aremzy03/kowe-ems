"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PaymentsTable } from "@/components/finance/PaymentsTable";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  Money,
  PageHeader,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { ConfirmDeleteModal, Toast } from "@/components/ui/client";
import { DeleteRecordsButton } from "@/components/academics/DeleteRecordsButton";
import { academicsApi, DELETE_STUDENT_WARNING, studentProfileApi, type StudentProfile } from "@/lib/api/academics";
import { assessmentApi, downloadBlob } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { StudentTranscriptsCard } from "@/components/transcripts/StudentTranscriptsCard";

function money(value?: string | null) {
  const n = Number(value ?? 0);
  return Number.isFinite(n) ? n : 0;
}

function formatDate(iso?: string | null) {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  return Number.isNaN(d.getTime())
    ? iso
    : new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(d);
}

function age(dob?: string) {
  if (!dob) return null;
  const birth = new Date(`${dob}T00:00:00`);
  if (Number.isNaN(birth.getTime())) return null;
  const now = new Date();
  let years = now.getFullYear() - birth.getFullYear();
  const m = now.getMonth() - birth.getMonth();
  if (m < 0 || (m === 0 && now.getDate() < birth.getDate())) years -= 1;
  return years;
}

const RELATIONSHIP: Record<string, string> = { mother: "Mother", father: "Father", guardian: "Guardian" };
const INVOICE_STATUS: Record<string, { label: string; variant: "success" | "warning" | "info" }> = {
  paid: { label: "Paid", variant: "success" },
  partially_paid: { label: "Part paid", variant: "warning" },
  unpaid: { label: "Unpaid", variant: "info" },
};

function Stat({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <div className="rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 bg-paper-card p-3">
      <p className="text-xs text-ink/70">{label}</p>
      <div className="mt-1 text-lg font-bold">{children}</div>
      {hint ? <p className="text-xs text-ink/70">{hint}</p> : null}
    </div>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[7.5rem_1fr] gap-3 py-1.5 text-sm sm:grid-cols-[9rem_1fr]">
      <dt className="text-ink/70">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

export default function StudentProfilePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();
  const [deleting, setDeleting] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);

  const queryKey = ["academics", "student-profile", id];
  const profile = useQuery({
    queryKey,
    queryFn: () => studentProfileApi.get(id),
    enabled: Boolean(id),
  });
  const s: StudentProfile | undefined = profile.data;

  const newCode = useMutation({
    mutationFn: () => academicsApi.students.regenerateLinkingCode(id),
    onSuccess: () => {
      setToast("New linking code issued. The old one no longer works.");
      void queryClient.invalidateQueries({ queryKey });
    },
    onError: (err) => setError(formatApiError(err, "Could not issue a new code")),
  });

  const removeStudent = useMutation({
    mutationFn: () => academicsApi.students.remove(id),
    onSuccess: () => {
      router.replace("/admin/students");
      // Drop, not refetch: this page is still mounted and its student is gone.
      queryClient.removeQueries({ queryKey: ["academics", "students"] });
      void queryClient.invalidateQueries({ queryKey: ["academics"], refetchType: "none" });
    },
  });

  async function reportCard(termId: string, label: string) {
    setDownloading(termId);
    setError(null);
    try {
      const blob = await assessmentApi.reportCardPdf(id, termId);
      downloadBlob(blob, `report-card-${s?.admission_number ?? "student"}-${label}.pdf`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Report card download failed");
    } finally {
      setDownloading(null);
    }
  }

  if (profile.isLoading) return <p className="text-sm text-ink/70">Loading student…</p>;
  if (profile.isError || !s) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-danger-ink">{formatApiError(profile.error, "Student not found.")}</p>
        <Link href="/admin/students" className="text-sm font-semibold underline">Back to students</Link>
      </div>
    );
  }

  const name = [s.first_name, s.last_name].filter(Boolean).join(" ");
  const current = s.terms.find((t) => t.is_current) ?? s.terms[0];
  const latestResults = s.terms.find((t) => t.results);
  const years = age(s.date_of_birth);

  return (
    <div className="space-y-6">
      <Link href="/admin/students" className="inline-block text-sm font-medium text-ink/70 underline">
        ← Students
      </Link>
      <PageHeader
        title={name || "Student"}
        description={[
          s.admission_number,
          s.current_enrollment
            ? `${s.current_enrollment.class_name} ${s.current_enrollment.arm_name} · ${s.current_enrollment.session_name} ${s.current_enrollment.term_name} term`
            : "Not enrolled this term",
        ]
          .filter(Boolean)
          .join(" · ")}
      />
      {error ? <p className="text-sm text-danger-ink">{error}</p> : null}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Class">
          {s.current_enrollment ? `${s.current_enrollment.class_name} ${s.current_enrollment.arm_name}` : "—"}
        </Stat>
        <Stat
          label="Attendance"
          hint={current ? `${current.session_name} ${current.term_name} term` : undefined}
        >
          {current?.attendance.attendance_percentage
            ? `${current.attendance.attendance_percentage}%`
            : current?.attendance.days_marked
              ? `${current.attendance.days_present}/${current.attendance.days_marked} days`
              : "Not marked yet"}
        </Stat>
        <Stat
          label="Latest average"
          hint={latestResults ? `${latestResults.session_name} ${latestResults.term_name} term` : undefined}
        >
          {latestResults?.results?.overall_average ?? "—"}
          {latestResults?.results?.class_position ? (
            <span className="ml-2 text-sm font-medium text-ink/70">
              pos. {latestResults.results.class_position}
            </span>
          ) : null}
        </Stat>
        <Stat label="Fees outstanding" hint={`of ${new Intl.NumberFormat().format(money(s.finance.invoiced_total))} invoiced`}>
          <Money amount={money(s.finance.outstanding_total)} />
        </Stat>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Details</CardTitle>
          </CardHeader>
          <CardBody>
            <dl className="divide-y divide-rule">
              <Row label="Date of birth">
                {formatDate(s.date_of_birth)}
                {years !== null ? <span className="text-ink/70"> · {years} years</span> : null}
              </Row>
              <Row label="Gender">{s.gender ? s.gender[0].toUpperCase() + s.gender.slice(1) : "—"}</Row>
              <Row label="Admitted">{formatDate(s.admission_date)}</Row>
              <Row label="Admission no.">
                <span style={{ fontFamily: "var(--font-mono)" }}>{s.admission_number}</span>
              </Row>
              <Row label="Linking code">
                <span className="flex flex-wrap items-center gap-2">
                  <span style={{ fontFamily: "var(--font-mono)" }}>{s.linking_code ?? "Used"}</span>
                  <Button variant="ghost" size="sm" disabled={newCode.isPending} onClick={() => newCode.mutate()}>
                    {newCode.isPending ? "Issuing…" : "Issue new code"}
                  </Button>
                </span>
              </Row>
            </dl>
            <p className="mt-3 text-xs text-ink/70">
              Edit details or guardians from the <Link href="/admin/students" className="underline">Students</Link> list.
            </p>
          </CardBody>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Parents and guardians</CardTitle>
          </CardHeader>
          <CardBody>
            {(s.guardian_links ?? []).length ? (
              <ul className="divide-y divide-rule text-sm">
                {(s.guardian_links ?? []).map((g) => (
                  <li key={g.id} className="flex flex-wrap items-start justify-between gap-2 py-2">
                    <div className="min-w-0">
                      <p className="font-medium">
                        {g.guardian_full_name || g.user_email || "Guardian"}{" "}
                        <span className="font-normal text-ink/70">
                          · {RELATIONSHIP[g.relationship_to_student ?? "guardian"]}
                        </span>
                      </p>
                      <p className="text-xs text-ink/70">
                        {[g.guardian_phone_number, g.user_email || g.guardian_email].filter(Boolean).join(" · ") || "No contact yet"}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {g.is_primary_contact ? <Badge variant="info">Primary</Badge> : null}
                      {g.user_email ? <Badge variant="success">Has app</Badge> : <Badge variant="default">Not signed up</Badge>}
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-ink/70">
                No guardian yet. Share the linking code with a parent, or add a contact on the Students page.
              </p>
            )}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Academic record</CardTitle>
        </CardHeader>
        <CardBody className="p-0">
          {s.terms.length === 0 ? (
            <p className="p-4 text-sm text-ink/70">No terms yet. Enrol the student to start their record.</p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Term</TH>
                  <TH>Class</TH>
                  <TH className="text-right">Average</TH>
                  <TH className="text-right">Position</TH>
                  <TH>Results</TH>
                  <TH className="text-right">Attendance</TH>
                  <TH />
                </TR>
              </THead>
              <TBody>
                {s.terms.map((t) => (
                  <TR key={t.term}>
                    <TD className="whitespace-nowrap">
                      {t.session_name} · {t.term_name}
                      {t.is_current ? <span className="ml-1 text-xs text-ink/70">(current)</span> : null}
                    </TD>
                    <TD>
                      {t.class_name ? `${t.class_name} ${t.arm_name ?? ""}` : "—"}
                      {t.enrollment_status && t.enrollment_status !== "active" ? (
                        <span className="ml-1 text-xs text-ink/70">({t.enrollment_status})</span>
                      ) : null}
                    </TD>
                    <TD className="text-right" style={{ fontFamily: "var(--font-mono)" }}>
                      {t.results?.overall_average ?? "—"}
                    </TD>
                    <TD className="text-right" style={{ fontFamily: "var(--font-mono)" }}>
                      {t.results?.class_position ?? "—"}
                    </TD>
                    <TD>
                      {!t.results ? (
                        <span className="text-sm text-ink/70">Not computed</span>
                      ) : t.results.is_published ? (
                        <Badge variant="success">Published</Badge>
                      ) : (
                        <Badge variant="info">Draft</Badge>
                      )}
                    </TD>
                    <TD className="text-right text-sm">
                      {t.attendance.attendance_percentage
                        ? `${t.attendance.attendance_percentage}%`
                        : t.attendance.days_marked
                          ? `${t.attendance.days_present}/${t.attendance.days_marked} days`
                          : "—"}
                      {t.attendance.days_absent ? (
                        <div className="text-xs text-ink/70">{t.attendance.days_absent} absent</div>
                      ) : null}
                    </TD>
                    <TD className="text-right">
                      {t.results ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={downloading === t.term}
                          onClick={() => reportCard(t.term, `${t.session_name}-${t.term_name}`.replace(/\W+/g, ""))}
                        >
                          {downloading === t.term ? "Preparing…" : "Report card"}
                        </Button>
                      ) : null}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardBody>
      </Card>

      <StudentTranscriptsCard
        studentId={id}
        admissionNumber={s.admission_number ?? ""}
        hasPublished={s.terms.some((t) => t.results?.is_published)}
        onDone={setToast}
      />

      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Fees</CardTitle>
          <p className="text-sm text-ink/70">
            Invoiced <Money amount={money(s.finance.invoiced_total)} /> · Paid{" "}
            <Money amount={money(s.finance.paid_total)} /> · Outstanding{" "}
            <Money amount={money(s.finance.outstanding_total)} />
          </p>
        </CardHeader>
        <CardBody className="p-0">
          {s.finance.invoices.length === 0 ? (
            <p className="p-4 text-sm text-ink/70">No invoices yet.</p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Term</TH>
                  <TH className="text-right">Amount</TH>
                  <TH className="text-right">Paid</TH>
                  <TH className="text-right">Balance</TH>
                  <TH>Status</TH>
                  <TH />
                </TR>
              </THead>
              <TBody>
                {s.finance.invoices.map((inv) => {
                  const status = INVOICE_STATUS[inv.status ?? "unpaid"] ?? INVOICE_STATUS.unpaid;
                  return (
                    <TR key={inv.id}>
                      <TD className="whitespace-nowrap">
                        {inv.session_name} · {inv.term_name}
                        <div className="text-xs text-ink/70">
                          {(inv.line_items ?? []).map((l) => l.name).filter(Boolean).join(", ")}
                        </div>
                      </TD>
                      <TD className="text-right"><Money amount={money(inv.total_amount)} /></TD>
                      <TD className="text-right"><Money amount={money(inv.amount_paid)} /></TD>
                      <TD className="text-right">
                        <Money amount={money(inv.outstanding_amount)} />
                        {money(inv.overpaid_amount) > 0 ? (
                          <div className="text-xs text-danger-ink">
                            Overpaid <Money amount={money(inv.overpaid_amount)} />
                          </div>
                        ) : null}
                      </TD>
                      <TD><Badge variant={status.variant}>{status.label}</Badge></TD>
                      <TD className="whitespace-nowrap text-right">
                        <Link href={`/admin/finance/invoices/${inv.id}`} className="text-sm font-medium underline">
                          Open
                        </Link>
                        {money(inv.outstanding_amount) > 0 ? (
                          <Link
                            href={`/admin/finance/payments/manual?invoice=${inv.id}`}
                            className="ml-3 text-sm font-medium underline"
                          >
                            Record payment
                          </Link>
                        ) : null}
                      </TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
          )}
        </CardBody>
      </Card>

      {s.finance.recent_payments.length ? (
        <Card>
          <CardHeader>
            <CardTitle>Recent payments</CardTitle>
          </CardHeader>
          <CardBody className="p-0">
            <PaymentsTable payments={s.finance.recent_payments} />
          </CardBody>
        </Card>
      ) : null}

      {s.enrollments.length > 1 ? (
        <Card>
          <CardHeader>
            <CardTitle>Enrollment history</CardTitle>
          </CardHeader>
          <CardBody>
            <ul className="divide-y divide-rule text-sm">
              {s.enrollments.map((e) => (
                <li key={e.id} className="flex flex-wrap justify-between gap-2 py-1.5">
                  <span>{e.session_name} · {e.term_name} term</span>
                  <span>
                    {e.class_name} {e.arm_name}
                    {e.status !== "active" ? <span className="ml-1 text-ink/70">({e.status})</span> : null}
                  </span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Delete records</CardTitle>
        </CardHeader>
        <CardBody className="space-y-4">
          <div className="flex flex-wrap gap-3">
            {(["attendance", "remarks", "contacts"] as const).map((what) => (
              <DeleteRecordsButton
                key={what}
                what={what}
                scope={{ student: id }}
                where={`of ${name || "this student"}`}
                onDone={setToast}
              />
            ))}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-4">
            <p className="max-w-prose text-sm text-ink/70">
              Deleting the student removes everything except payment records, which are kept for six years.
            </p>
            <Button
              variant="destructive"
              size="sm"
              onClick={() => {
                removeStudent.reset();
                setDeleting(true);
              }}
            >
              Delete student
            </Button>
          </div>
        </CardBody>
      </Card>

      <ConfirmDeleteModal
        open={deleting}
        onClose={() => !removeStudent.isPending && setDeleting(false)}
        onConfirm={() => removeStudent.mutate()}
        title={`Delete ${name || "this student"}?`}
        description={DELETE_STUDENT_WARNING}
        pending={removeStudent.isPending}
        error={removeStudent.isError ? formatApiError(removeStudent.error, "Could not delete the student") : null}
      />

      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
