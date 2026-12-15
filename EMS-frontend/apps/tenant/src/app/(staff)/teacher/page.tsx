"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  PageHeader,
} from "@/components/ui";
import {
  assessmentApi,
  type AssignmentProgress,
  type FormClassProgress,
} from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";
import { useAppSession } from "@/lib/auth/use-app-session";
import { TeacherToday } from "@/components/timetable/TodayLessons";

const LINK = "text-sm font-semibold text-accent-1 underline-offset-2 hover:underline";

function assignmentStatus(a: AssignmentProgress): {
  label: string;
  variant: "success" | "warning" | "info" | "default";
} {
  if (a.is_published) return { label: "Published", variant: "default" };
  if (a.components.length === 0) return { label: "No scheme yet", variant: "default" };
  if (a.ready_at) return { label: "Ready for review", variant: "success" };
  if (a.is_complete) return { label: "All marks in", variant: "success" };
  const any = a.components.some((c) => c.scored > 0);
  return any ? { label: "In progress", variant: "warning" } : { label: "Not started", variant: "info" };
}

function missingSummary(a: AssignmentProgress): string | null {
  if (a.components.length === 0 || a.student_count === 0) return null;
  const missing = a.components.filter((c) => c.scored < a.student_count);
  if (missing.length === 0) return null;
  const untouched = missing.filter((c) => c.scored === 0).map((c) => c.name);
  if (untouched.length === missing.length) return `${untouched.join(", ")} not started`;
  return `${missing.map((c) => c.name).join(", ")} still missing scores`;
}

function AssignmentCard({ a }: { a: AssignmentProgress }) {
  const status = assignmentStatus(a);
  const missing = missingSummary(a);
  return (
    <Card>
      <CardHeader className="flex items-start justify-between gap-2">
        <div>
          <CardTitle>{a.subject_name}</CardTitle>
          <p className="mt-1 text-sm text-ink/70">{a.class_name}</p>
        </div>
        <Badge variant={status.variant}>{status.label}</Badge>
      </CardHeader>
      <CardBody className="space-y-3">
        {a.components.length > 0 ? (
          <ul className="space-y-1.5 text-sm">
            {a.components.map((c) => {
              const pct = a.student_count ? Math.round((c.scored / a.student_count) * 100) : 0;
              return (
                <li key={c.id}>
                  <div className="flex justify-between gap-2">
                    <span>{c.name}</span>
                    <span className="text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                      {c.scored} of {a.student_count}
                    </span>
                  </div>
                  <div className="mt-1 h-1.5 rounded-full bg-ink/10" aria-hidden>
                    <div
                      className={`h-1.5 rounded-full ${pct >= 100 ? "bg-success" : "bg-accent-1"}`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-sm text-ink/70">Ask an admin to set this subject&apos;s assessment scheme.</p>
        )}
        {missing && !a.is_published ? <p className="text-xs text-ink/70">{missing}</p> : null}
        {!a.is_published ? (
          <Link href={`/teacher/marks?assignment=${a.assignment}`} className={LINK} style={{ fontFamily: "var(--font-heading)" }}>
            {a.is_complete ? "Review marks" : "Enter marks"}
          </Link>
        ) : null}
      </CardBody>
    </Card>
  );
}

const REGISTER_TEXT: Record<FormClassProgress["register_today"], string> = {
  taken: "Register taken today",
  partial: "Register partly taken today",
  not_taken: "Register not taken today",
  no_school: "No school today",
};

function FormClassCard({ c }: { c: FormClassProgress }) {
  const registerDue = c.register_today === "not_taken" || c.register_today === "partial";
  return (
    <Card>
      <CardHeader>
        <CardTitle>{c.class_name}</CardTitle>
        <p className="mt-1 text-sm text-ink/70">
          Form teacher · {c.student_count} {c.student_count === 1 ? "student" : "students"}
        </p>
      </CardHeader>
      <CardBody className="space-y-3 text-sm">
        <ul className="space-y-2">
          <li className="flex flex-wrap items-center justify-between gap-2">
            <span className={registerDue ? "font-semibold text-accent-2-ink" : ""}>
              {REGISTER_TEXT[c.register_today]}
              {c.register_today === "partial" ? ` (${c.register_marked_today} of ${c.student_count})` : ""}
            </span>
            {c.register_today !== "no_school" ? (
              <Link href="/teacher/attendance" className={LINK}>
                {registerDue ? "Take register" : "Open register"}
              </Link>
            ) : null}
          </li>
          <li className="flex flex-wrap items-center justify-between gap-2">
            <span>
              {c.is_published
                ? "Results published"
                : c.results_calculated === 0
                  ? "Results not calculated yet"
                  : c.remarks_to_write === 0
                    ? "All remarks written"
                    : `${c.remarks_to_write} ${c.remarks_to_write === 1 ? "remark" : "remarks"} still to write`}
            </span>
            <Link href={c.results_calculated === 0 && !c.is_published ? "/teacher/broadsheet" : "/teacher/remarks"} className={LINK}>
              {c.results_calculated === 0 && !c.is_published ? "Broadsheet" : "Remarks"}
            </Link>
          </li>
        </ul>
        <Link href="/teacher/class" className={LINK}>
          Class list and guardians
        </Link>
      </CardBody>
    </Card>
  );
}

export default function TeacherHomePage() {
  const { displayName } = useAppSession();
  const progress = useQuery({
    queryKey: ["assessment", "my-progress", "home"],
    queryFn: () => assessmentApi.myProgress(),
  });
  const data = progress.data;

  return (
    <div>
      <PageHeader
        title={`Welcome, ${displayName}`}
        description={data?.term_name ? `What's left to do in ${data.term_name}` : "Your classes this term"}
      />
      {progress.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
      {progress.isError ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(progress.error, "Could not load your classes")}
        </p>
      ) : null}

      <div className="mb-8">
        <TeacherToday />
      </div>

      {data ? (
        <>
          {data.form_classes.length > 0 ? (
            <section className="mb-8" aria-label="Form class">
              <h2 className="mb-3 text-xl font-bold" style={{ fontFamily: "var(--font-heading)" }}>
                Form class
              </h2>
              <div className="grid gap-4 sm:grid-cols-2">
                {data.form_classes.map((c) => (
                  <FormClassCard key={`${c.class_level}:${c.arm}`} c={c} />
                ))}
              </div>
            </section>
          ) : null}

          <section aria-label="Subjects you teach">
            <h2 className="mb-3 text-xl font-bold" style={{ fontFamily: "var(--font-heading)" }}>
              Mark entry
            </h2>
            {data.assignments.length === 0 ? (
              <p className="text-sm text-ink/70">No subjects assigned to you this term.</p>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {data.assignments.map((a) => (
                  <AssignmentCard key={a.assignment} a={a} />
                ))}
              </div>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
