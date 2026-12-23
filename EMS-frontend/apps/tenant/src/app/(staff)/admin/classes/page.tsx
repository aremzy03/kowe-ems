"use client";

import { Suspense } from "react";
import Link from "next/link";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Figure, joinNames, percent, plural, score } from "@/components/classes/figures";
import { TermSelect } from "@/components/classes/TermSelect";
import {
  Card,
  EmptyState,
  PageHeader,
  SectionError,
  SectionLoading,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  buttonClass,
} from "@/components/ui";
import { academicsApi, currentTerm } from "@/lib/api/academics";
import { classesApi, classHref, type ClassListRow } from "@/lib/api/classes";
import { useAppSession } from "@/lib/auth/use-app-session";
import { useListParams } from "@/lib/list-params";
import { termsInOrder } from "@/lib/terms";
import { usePageTitle } from "@/lib/use-page-title";

const NUM = "text-right font-mono tabular-nums";
const FILTERS = { term: "" };

export default function ClassesPage() {
  return (
    <Suspense fallback={null}>
      <ClassesInner />
    </Suspense>
  );
}

/** What this class still needs, in words; empty when it is covered. */
function needs(row: ClassListRow): string[] {
  if (!row.students) return [];
  const out: string[] = [];
  if (row.arms_without_form_teacher.length) {
    out.push(
      row.arms.length === 1
        ? "Form teacher"
        : `Form teacher for ${joinNames(row.arms_without_form_teacher)}`,
    );
  }
  if (!row.subject_count) out.push("Subject list");
  else if (row.subjects_without_teacher) {
    out.push(`Teachers for ${plural(row.subjects_without_teacher, "subject")}`);
  }
  return out;
}

function Needs({ row }: { row: ClassListRow }) {
  const items = needs(row);
  if (!items.length) return <span className="text-ink/70">{row.students ? "Nothing" : "No students yet"}</span>;
  return (
    <ul className="space-y-0.5">
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

const armNames = (row: ClassListRow) => row.arms.map((arm) => arm.name).join(", ") || null;

function ClassesInner() {
  const { schoolName } = useAppSession();
  usePageTitle("Classes", schoolName);
  const list = useListParams({ defaults: FILTERS });
  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: () => academicsApi.terms.list() });
  const term = list.filters.term || (currentTerm(terms.data) ?? termsInOrder(terms.data ?? []).at(-1))?.id || "";
  const classes = useQuery({
    queryKey: ["academics", "class-list", term],
    queryFn: () => classesApi.list(term),
    enabled: Boolean(term),
    staleTime: 0,
    placeholderData: keepPreviousData,
  });
  const rows = classes.data?.classes ?? [];
  // Only a chosen term travels in the link; the current one is the default there too.
  const href = (row: ClassListRow) => classHref(row.id, { term: list.filters.term });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Classes"
        description="Open a class to compare its arms, teachers, attendance and results."
        actions={
          terms.data?.length ? (
            <TermSelect
              id="classes-term"
              terms={terms.data}
              value={term}
              onChange={(next) => list.setFilter("term", next)}
            />
          ) : null
        }
      />
      {terms.isError ? (
        <SectionError what="terms" error={terms.error} onRetry={() => void terms.refetch()} />
      ) : terms.data && !terms.data.length ? (
        <EmptyState
          headline="No terms yet"
          body="Classes are shown one term at a time. Add this session's terms first."
          primaryAction={
            <Link href="/admin/academics?tab=terms" className={buttonClass()}>
              Add terms
            </Link>
          }
        />
      ) : classes.isError ? (
        <SectionError what="classes" error={classes.error} onRetry={() => void classes.refetch()} />
      ) : !classes.data ? (
        <SectionLoading label="Loading classes…" />
      ) : !rows.length ? (
        <EmptyState
          headline="No classes yet"
          body="Add your classes and their arms in Academics. They'll be listed here."
          primaryAction={
            <Link href="/admin/academics?tab=classes" className={buttonClass()}>
              Add classes
            </Link>
          }
        />
      ) : (
        <Card
          className="overflow-hidden transition-opacity duration-150 aria-busy:opacity-60"
          aria-busy={classes.isPlaceholderData}
        >
          <ul className="divide-y divide-rule sm:hidden" aria-label="Classes">
            {rows.map((row) => (
              <li key={row.id} className="p-4 text-sm">
                <div className="flex items-baseline justify-between gap-3">
                  <Link
                    href={href(row)}
                    className="py-1 font-heading text-lg font-semibold underline underline-offset-2"
                  >
                    {row.name}
                  </Link>
                  <span className="text-ink/70">{plural(row.students, "student")}</span>
                </div>
                <dl className="mt-2 grid grid-cols-3 gap-3">
                  {[
                    ["Arms", armNames(row), "No arms"],
                    ["Attendance", percent(row.attendance_rate), "Not marked yet"],
                    ["Average", score(row.average), "Not computed yet"],
                  ].map(([label, value, empty]) => (
                    <div key={label} className="min-w-0">
                      <dt className="text-xs text-ink/70">{label}</dt>
                      <dd className="mt-0.5 font-mono tabular-nums">
                        <Figure value={value} empty={empty as string} />
                      </dd>
                    </div>
                  ))}
                </dl>
                {needs(row).length ? (
                  <div className="mt-3">
                    <p className="text-xs text-ink/70">Still needs</p>
                    <Needs row={row} />
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
          <div className="hidden sm:block">
            <Table bare>
              <THead>
                <TR>
                  <TH>Class</TH>
                  <TH>Arms</TH>
                  <TH className="text-right">Students</TH>
                  <TH className="text-right">Attendance</TH>
                  <TH className="text-right">Average</TH>
                  <TH>Still needs</TH>
                </TR>
              </THead>
              <TBody>
                {rows.map((row) => (
                  <TR key={row.id} className="align-top">
                    <TH scope="row" className="whitespace-nowrap">
                      <Link href={href(row)} className="underline underline-offset-2">
                        {row.name}
                      </Link>
                    </TH>
                    <TD className="whitespace-nowrap font-mono">
                      <Figure value={armNames(row)} empty="No arms" />
                    </TD>
                    <TD className={NUM}>{row.students}</TD>
                    <TD className={NUM}>
                      <Figure value={percent(row.attendance_rate)} empty="Not marked yet" />
                    </TD>
                    <TD className={NUM}>
                      <Figure value={score(row.average)} empty="Not computed yet" />
                    </TD>
                    <TD>
                      <Needs row={row} />
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </div>
        </Card>
      )}
    </div>
  );
}
