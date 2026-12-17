"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { AttendanceStatusBadge } from "@/components/attendance/AttendanceStatusBadge";
import { AnnouncementList } from "@/components/parent/AnnouncementList";
import { PendingCodes } from "@/components/parent/PendingCodes";
import { ChildToday } from "@/components/timetable/TodayLessons";
import {
  buttonClass,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  Money,
  PageHeader,
  SectionError,
} from "@/components/ui";
import { assessmentApi } from "@/lib/api/assessment";
import { attendanceApi } from "@/lib/api/attendance";
import { financeApi, type Invoice } from "@/lib/api/finance";
import { useAppSession } from "@/lib/auth/use-app-session";
import { childSubtitle, childTermLabel, useParentChildren } from "@/lib/parent/children";

const LINK =
  "inline-flex min-h-11 items-center text-sm font-semibold text-accent-1-ink underline-offset-2 hover:underline sm:min-h-0";

function balanceOf(inv: Invoice): number {
  if (inv.outstanding_amount != null && inv.outstanding_amount !== "") {
    const remaining = Number(inv.outstanding_amount);
    return Number.isFinite(remaining) ? Math.max(0, remaining) : 0;
  }
  const due = Number(inv.amount_due ?? inv.total_amount ?? 0);
  const paid = Number(inv.amount_paid ?? 0);
  return Math.max(0, due - paid);
}

function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

type ResultsPayload = {
  is_published?: boolean;
  summary?: { overall_average?: string; position_display?: string | null; class_position?: number | null } | null;
};

type DailyPayload = { results?: { date?: string; status?: string; remarks?: string }[] };

/**
 * What needs attention for the selected child (item 12e): money owed,
 * unconfirmed payments, the latest published result and today's register.
 */
export default function ParentHomePage() {
  const { displayName } = useAppSession();
  const { children, selected, isLoading, error: childrenError } = useParentChildren();
  const childId = selected?.id;
  const terms = selected?.terms ?? [];
  const currentTermId = selected?.currentTermId ?? "";

  const invoices = useQuery({
    queryKey: ["finance", "my-invoices"],
    queryFn: () => financeApi.myInvoices(),
    enabled: Boolean(childId),
  });
  // Newest term with published results: try the current term, then the one before.
  const resultTerms = terms.slice(0, 2);
  const latest = useQuery({
    queryKey: ["assessment", "home-latest-result", childId, resultTerms.map((t) => t.id).join(",")],
    queryFn: async () => {
      for (const term of resultTerms) {
        const data = (await assessmentApi.studentResults(childId!, term.id)) as ResultsPayload;
        if (data.summary && data.is_published !== false) return { term, data };
      }
      return null;
    },
    enabled: Boolean(childId && resultTerms.length),
  });
  const daily = useQuery({
    queryKey: ["attendance", "parent-daily", childId, currentTermId],
    queryFn: () => attendanceApi.parentDaily(childId!, currentTermId) as Promise<DailyPayload>,
    enabled: Boolean(childId && currentTermId),
  });

  const mine = (invoices.data ?? []).filter((inv) => inv.student === childId);
  // Optional fees (uniform, bus) are never owed; they show on the Fees page.
  const open = mine.filter((inv) => !inv.is_optional && balanceOf(inv) > 0);
  const owed = open.reduce((sum, inv) => sum + balanceOf(inv), 0);
  const payHref =
    open.length === 1
      ? `/parent/fees/pay?invoice=${open[0].id}`
      : `/parent/fees/pay?invoices=${open.map((inv) => inv.id).join(",")}`;
  const unconfirmed = mine.flatMap((inv) =>
    (inv.payments ?? []).filter((p) => p.gateway !== "manual" && p.status === "pending"),
  );
  const today = todayIso();
  const todayMark = (daily.data?.results ?? []).find((row) => row.date === today);
  const weekday = new Date().getDay();
  const latestData = latest.data;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6">
      <PageHeader
        title={displayName ? `Hello, ${displayName}` : "Home"}
        description={
          selected
            ? `${selected.name}${childSubtitle(selected) ? ` · ${childSubtitle(selected)}` : ""}`
            : "Link a student with a school-issued code to get started."
        }
      />
      <PendingCodes />
      {isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}

      {!isLoading && !childrenError && children.length === 0 ? (
        <EmptyState
          headline="No linked students"
          body="Redeem the linking code your school gave you to see fees, results and attendance."
          primaryAction={
            <Link href="/link-student" className={LINK}>
              Link student
            </Link>
          }
        />
      ) : null}

      {selected ? (
        <div className="grid gap-4 md:grid-cols-3">
          <Card>
            <CardHeader>
              <CardTitle as="h2">Fees</CardTitle>
            </CardHeader>
            <CardBody className="space-y-3">
              {invoices.isLoading ? (
                <p className="text-sm text-ink/70">Loading…</p>
              ) : invoices.isError && invoices.data === undefined ? (
                // Never "No invoices yet" when we simply couldn't ask: a parent could think fees are settled.
                <SectionError compact what="your fees" error={invoices.error} onRetry={() => void invoices.refetch()} />
              ) : owed > 0 ? (
                <>
                  <p className="text-sm text-ink/70">Balance to pay</p>
                  <p className="text-2xl font-bold text-accent-2-ink">
                    <Money amount={owed} />
                  </p>
                  <div>
                    <Link href={payHref} className={buttonClass({ size: "sm", className: "min-h-11" })}>
                      Pay now
                    </Link>
                  </div>
                </>
              ) : (
                <p className="text-sm">{mine.length ? "Nothing to pay. All fees are settled." : "No invoices yet."}</p>
              )}
              {unconfirmed.length ? (
                <p className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-3 py-2 text-sm">
                  {unconfirmed.length === 1
                    ? "An online payment isn't confirmed yet."
                    : `${unconfirmed.length} online payments aren't confirmed yet.`}{" "}
                  <Link href="/parent/fees" className="font-semibold underline">
                    Check it
                  </Link>{" "}
                  before paying again.
                </p>
              ) : null}
              <Link href="/parent/fees" className={LINK}>
                All invoices
              </Link>
            </CardBody>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle as="h2">Results</CardTitle>
            </CardHeader>
            <CardBody className="space-y-3">
              {latest.isLoading ? (
                <p className="text-sm text-ink/70">Loading…</p>
              ) : latest.isError && latest.data === undefined ? (
                <SectionError compact what="results" error={latest.error} onRetry={() => void latest.refetch()} />
              ) : latestData ? (
                <>
                  <p className="text-sm text-ink/70">{childTermLabel(latestData.term)}</p>
                  <div className="flex gap-6">
                    <div>
                      <p className="text-xs text-ink/70">Average</p>
                      <p className="font-mono text-2xl font-bold">
                        {latestData.data.summary?.overall_average ?? "—"}
                      </p>
                    </div>
                    <div>
                      <p className="text-xs text-ink/70">Position</p>
                      <p className="font-mono text-2xl font-bold">
                        {latestData.data.summary?.position_display ?? latestData.data.summary?.class_position ?? "—"}
                      </p>
                    </div>
                  </div>
                </>
              ) : (
                <p className="text-sm">No results published yet this term.</p>
              )}
              <Link href="/parent/results" className={LINK}>
                Results and report cards
              </Link>
            </CardBody>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle as="h2">Today</CardTitle>
            </CardHeader>
            <CardBody className="space-y-3">
              {!currentTermId ? (
                <p className="text-sm">Not in a class this term.</p>
              ) : daily.isLoading ? (
                <p className="text-sm text-ink/70">Loading…</p>
              ) : daily.isError && daily.data === undefined ? (
                <SectionError compact what="today's register" error={daily.error} onRetry={() => void daily.refetch()} />
              ) : todayMark ? (
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <AttendanceStatusBadge status={todayMark.status} />
                  {todayMark.remarks ? <span className="text-ink/70">{todayMark.remarks}</span> : null}
                </p>
              ) : (
                <p className="text-sm">
                  {weekday === 0 || weekday === 6 ? "No school today." : "The register for today isn't in yet."}
                </p>
              )}
              {selected.formTeacher ? (
                <p className="text-sm text-ink/70">Form teacher: {selected.formTeacher}</p>
              ) : null}
              <Link href="/parent/attendance" className={LINK}>
                Attendance this term
              </Link>
            </CardBody>
          </Card>
        </div>
      ) : null}

      {selected && currentTermId ? <ChildToday childId={selected.id} termId={currentTermId} /> : null}

      <AnnouncementList limit={3} />
    </div>
  );
}
