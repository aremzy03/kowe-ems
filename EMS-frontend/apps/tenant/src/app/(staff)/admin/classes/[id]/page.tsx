"use client";

import { Suspense } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ClassArms } from "@/components/classes/ClassArms";
import { ClassStudents, type ClassFilters } from "@/components/classes/ClassStudents";
import { ClassSubjectsTable } from "@/components/classes/ClassSubjectsTable";
import { joinNames, percent, plural, score } from "@/components/classes/figures";
import { TermSelect } from "@/components/classes/TermSelect";
import {
  EmptyState,
  KpiCard,
  Label,
  PageHeader,
  PencilAside,
  SectionError,
  SectionLoading,
  Select,
  buttonClass,
} from "@/components/ui";
import { academicsApi, currentTerm } from "@/lib/api/academics";
import { classesApi, type ClassOverview } from "@/lib/api/classes";
import { useAppSession } from "@/lib/auth/use-app-session";
import { useListParams } from "@/lib/list-params";
import { termsInOrder } from "@/lib/terms";
import { usePageTitle } from "@/lib/use-page-title";

const FILTERS: ClassFilters = { term: "", arm: "", q: "" };

export default function ClassPage() {
  return (
    <Suspense fallback={null}>
      <ClassPageInner />
    </Suspense>
  );
}

/** The one thing to chase first, or null when nothing is waiting. */
function pencilNote(data: ClassOverview): string | null {
  const noTeacher = data.arms.filter((arm) => arm.students && !arm.form_teacher).map((arm) => arm.name);
  if (noTeacher.length) {
    return `${data.name} ${joinNames(noTeacher)} ${noTeacher.length === 1 ? "has" : "have"} no form teacher, so no teacher can take the register.`;
  }
  const behind = data.arms.filter((arm) => arm.register_status === "behind" || arm.register_status === "pending");
  if (behind.length) {
    return `${data.name} ${joinNames(behind.map((arm) => arm.name))} ${behind.length === 1 ? "is" : "are"} behind on registers this term.`;
  }
  return null;
}

function ClassFigures({ data }: { data: ClassOverview }) {
  const { totals } = data;
  const gaps = totals.subjects_without_teacher;
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <KpiCard
        label="Students"
        value={totals.students.toLocaleString("en-NG")}
        delta={data.arms.length === 1 ? `Arm ${data.arms[0].name}` : plural(data.arms.length, "arm")}
      />
      <KpiCard
        label="Attendance"
        value={percent(totals.attendance_rate) ?? "—"}
        delta={totals.attendance_rate === null ? "Not marked yet" : undefined}
        rate={totals.attendance_rate === null ? undefined : Number(totals.attendance_rate)}
      />
      <KpiCard
        label="Average"
        value={score(totals.average) ?? "—"}
        delta={totals.average === null ? "Not computed yet" : "Last computed results"}
      />
      <KpiCard
        label="Without a teacher"
        value={totals.subject_count ? String(gaps) : "—"}
        tone={gaps ? "coral" : "ink"}
        delta={totals.subject_count ? `of ${plural(totals.subject_count, "subject")}` : "No subject list"}
      />
    </div>
  );
}

function ClassPageInner() {
  const { id } = useParams<{ id: string }>();
  const { schoolName } = useAppSession();
  const list = useListParams({ defaults: FILTERS });
  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: () => academicsApi.terms.list() });
  const term = list.filters.term || (currentTerm(terms.data) ?? termsInOrder(terms.data ?? []).at(-1))?.id || "";
  const arm = list.filters.arm;

  const overview = useQuery({
    queryKey: ["academics", "class-overview", id, term, arm],
    queryFn: () => classesApi.overview(id, { term, arm }),
    enabled: Boolean(id && term),
    // Results and registers change on other screens: always check on arrival.
    staleTime: 0,
    placeholderData: keepPreviousData,
  });
  const data = overview.data;
  usePageTitle(data?.name ?? "Class", schoolName);
  const isCurrent = data?.term.id === currentTerm(terms.data)?.id;
  // A past term's gaps are history, not something to chase.
  const note = data && isCurrent ? pencilNote(data) : null;
  const armName = data?.arm_choices.find((choice) => choice.id === arm)?.name;

  return (
    <div className="space-y-6">
      <Link
        href={list.filters.term ? `/admin/classes?term=${list.filters.term}` : "/admin/classes"}
        className="inline-block py-1 text-sm font-medium text-ink/70 underline underline-offset-2"
      >
        All classes
      </Link>
      <PageHeader
        title={data?.name ?? "Class"}
        description="Arms, teachers, attendance and results for one term."
        actions={
          terms.data?.length ? (
            <div className="grid w-full gap-3 sm:w-auto sm:grid-cols-[17rem_auto]">
              <TermSelect
                id="class-term"
                terms={terms.data}
                value={term}
                onChange={(next) => list.setFilter("term", next)}
              />
              {data && data.arm_choices.length > 1 ? (
                <div className="sm:min-w-28">
                  <Label htmlFor="class-arm">Arm</Label>
                  <Select
                    id="class-arm"
                    className="min-h-11"
                    value={arm}
                    onChange={(event) => list.setFilter("arm", event.target.value)}
                  >
                    <option value="">All arms</option>
                    {data.arm_choices.map((choice) => (
                      <option key={choice.id} value={choice.id}>
                        {choice.name}
                      </option>
                    ))}
                  </Select>
                </div>
              ) : null}
            </div>
          ) : null
        }
      />

      {terms.isError ? (
        <SectionError what="terms" error={terms.error} onRetry={() => void terms.refetch()} />
      ) : terms.data && !terms.data.length ? (
        <EmptyState
          headline="No terms yet"
          body="A class page shows one term at a time. Add this session's terms first."
          primaryAction={
            <Link href="/admin/academics?tab=terms" className={buttonClass()}>
              Add terms
            </Link>
          }
        />
      ) : overview.isError ? (
        <SectionError what="this class" error={overview.error} onRetry={() => void overview.refetch()} />
      ) : !data ? (
        <SectionLoading label="Loading class…" />
      ) : (
        <div
          className="space-y-6 transition-opacity duration-150 aria-busy:opacity-60"
          aria-busy={overview.isPlaceholderData}
        >
          <ClassFigures data={data} />
          {note ? <PencilAside>{note}</PencilAside> : null}
          <ClassArms data={data} />
          <ClassSubjectsTable data={data} />
          <ClassStudents
            classId={id}
            className={armName ? `${data.name} ${armName}` : data.name}
            termName={isCurrent ? undefined : `${data.term.session_name} ${data.term.name} term`}
            term={term}
            list={list}
          />
        </div>
      )}
    </div>
  );
}
