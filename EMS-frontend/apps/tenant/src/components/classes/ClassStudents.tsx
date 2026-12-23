"use client";

import Link from "next/link";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Card,
  CardHeader,
  CardTitle,
  Input,
  Label,
  Pager,
  SectionError,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { classesApi } from "@/lib/api/classes";
import { useClampPage, type ListParams } from "@/lib/list-params";
import { DashNote, Figure, percent, score } from "./figures";

const NUM = "text-right font-mono tabular-nums";

export type ClassFilters = { term: string; arm: string; q: string };

export function ClassStudents({
  classId,
  className,
  termName,
  term,
  list,
}: {
  classId: string;
  /** The class, with its arm when one is chosen. */
  className: string;
  /** Set when the term shown is not the current one. */
  termName?: string;
  term: string;
  list: ListParams<ClassFilters>;
}) {
  const params = { term, arm: list.filters.arm, search: list.filters.q, page: list.page };
  const students = useQuery({
    queryKey: ["academics", "class-students", classId, params],
    queryFn: () => classesApi.students(classId, params),
    placeholderData: keepPreviousData,
  });
  useClampPage(list, students);
  const rows = students.data?.results ?? [];

  return (
    <section aria-labelledby="class-students" className="space-y-3">
      <Card className="overflow-hidden">
        <CardHeader className="flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
          <CardTitle as="h2" id="class-students">
            Students
          </CardTitle>
          <div className="w-full sm:w-64">
            <Label htmlFor="class-student-search">Search</Label>
            <Input
              id="class-student-search"
              placeholder="Name or admission number"
              value={list.searchInput}
              onChange={(event) => list.setSearch(event.target.value)}
            />
          </div>
        </CardHeader>
        {students.isError ? (
          <div className="p-5">
            <SectionError what="students" error={students.error} onRetry={() => void students.refetch()} />
          </div>
        ) : students.isLoading ? (
          <p role="status" className="p-5 text-sm text-ink/70">
            Loading students…
          </p>
        ) : rows.length === 0 ? (
          <p className="p-5 text-sm text-ink/70">
            {list.filters.q ? (
              `No student here matches “${list.filters.q}”.`
            ) : (
              <>
                Nobody is in {className} {termName ? `in ${termName}` : "this term"}.{" "}
                <Link href="/admin/enrollment" className="font-medium underline underline-offset-2">
                  Place students in Enrollment
                </Link>
                .
              </>
            )}
          </p>
        ) : (
          <div aria-busy={students.isPlaceholderData}>
            <ul className="divide-y divide-rule sm:hidden" aria-label="Students">
              {rows.map((row) => (
                <li key={row.id} className="p-4 text-sm">
                  <Link
                    href={`/admin/students/${row.id}`}
                    className="inline-block py-1 text-base font-medium underline underline-offset-2"
                  >
                    {row.name}
                  </Link>
                  <p className="text-ink/70">
                    <span className="font-mono">{row.admission_number}</span> · Arm {row.arm_name}
                  </p>
                  <dl className="mt-2 grid grid-cols-3 gap-3">
                    {[
                      ["Attendance", percent(row.attendance_rate), "Not marked yet"],
                      ["Average", score(row.average), "Not computed yet"],
                      ["Position", row.position === null ? null : String(row.position), "Not computed yet"],
                    ].map(([label, value, empty]) => (
                      <div key={label}>
                        <dt className="text-xs text-ink/70">{label}</dt>
                        <dd className="mt-0.5 font-mono tabular-nums">
                          <Figure value={value} empty={empty as string} dash />
                        </dd>
                      </div>
                    ))}
                  </dl>
                </li>
              ))}
            </ul>
            <div className="hidden sm:block">
              <Table bare>
                <THead>
                  <TR>
                    <TH>Student</TH>
                    <TH>Admission no.</TH>
                    <TH>Arm</TH>
                    <TH className="text-right">Attendance</TH>
                    <TH className="text-right">Average</TH>
                    <TH className="text-right">Position in arm</TH>
                  </TR>
                </THead>
                <TBody>
                  {rows.map((row) => (
                    <TR key={row.id}>
                      <TD>
                        <Link
                          href={`/admin/students/${row.id}`}
                          className="font-medium underline-offset-2 hover:underline"
                        >
                          {row.name}
                        </Link>
                      </TD>
                      <TD className="whitespace-nowrap font-mono">{row.admission_number}</TD>
                      <TD>{row.arm_name}</TD>
                      <TD className={NUM}>
                        <Figure value={percent(row.attendance_rate)} empty="Not marked yet" dash />
                      </TD>
                      <TD className={NUM}>
                        <Figure value={score(row.average)} empty="Not computed yet" dash />
                      </TD>
                      <TD className={NUM}>
                        <Figure
                          value={row.position === null ? null : String(row.position)}
                          empty="Not computed yet"
                          dash
                        />
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
            {rows.some((row) => row.attendance_rate === null || row.average === null) ? (
              <DashNote>not marked or not computed yet</DashNote>
            ) : null}
          </div>
        )}
      </Card>
      {students.data ? (
        <Pager
          label="Students"
          page={list.page}
          pageSize={LIST_PAGE_SIZE}
          count={students.data.count}
          onPage={list.setPage}
          busy={students.isPlaceholderData}
          noun={["student", "students"]}
        />
      ) : null}
    </section>
  );
}
