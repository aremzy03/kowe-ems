import Link from "next/link";
import { Card, CardHeader, CardTitle, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import type { ClassOverview, ClassSubject } from "@/lib/api/classes";
import { DashNote, Figure, joinNames, score } from "./figures";

const NUM = "text-right font-mono tabular-nums";
const LINK = "font-medium underline underline-offset-2";

/** One line per teacher with the arms they take, so four arms with one teacher read as one line. */
function Teachers({ subject, single }: { subject: ClassSubject; single: boolean }) {
  const byTeacher = new Map<string, { name: string; arms: string[] }>();
  for (const { teacher, arm_name } of subject.teachers) {
    if (!teacher) continue;
    const entry = byTeacher.get(teacher.id) ?? { name: teacher.name, arms: [] };
    entry.arms.push(arm_name);
    byTeacher.set(teacher.id, entry);
  }
  const missing = subject.teachers.filter((row) => row.missing).map((row) => row.arm_name);
  if (!byTeacher.size && !missing.length) return <Figure value={null} empty="No teacher" />;
  return (
    <ul className="space-y-0.5">
      {[...byTeacher.values()].map((entry) => (
        <li key={entry.name + entry.arms.join()}>
          {entry.name}
          {single ? null : <span className="text-ink/70"> · {joinNames(entry.arms)}</span>}
        </li>
      ))}
      {missing.length ? (
        <li className="font-medium text-danger-ink">
          No teacher{single ? "" : ` · ${joinNames(missing)}`}
        </li>
      ) : null}
    </ul>
  );
}

function range(subject: ClassSubject): string | null {
  if (subject.lowest === null) return null;
  return `${score(subject.lowest)} to ${score(subject.highest)}`;
}

function OffListNote() {
  return (
    <span className="block font-body text-xs font-normal text-ink/70">Not on the class&apos;s subject list</span>
  );
}

export function ClassSubjectsTable({ data }: { data: ClassOverview }) {
  const single = data.arm_choices.length < 2 || data.arms.length < 2;
  const offList = (subject: ClassSubject) => !subject.on_class_list && data.totals.subject_count > 0;
  const gaps = data.totals.subjects_without_teacher;
  return (
    <Card className="overflow-hidden">
      <CardHeader className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <CardTitle as="h2">Subjects</CardTitle>
        {gaps ? (
          <Link href={`/admin/assignments?tab=subjects&term=${data.term.id}`} className={`text-sm ${LINK}`}>
            Assign subject teachers
          </Link>
        ) : null}
      </CardHeader>
      {data.totals.subject_count === 0 ? (
        <p className="border-b border-rule p-5 text-sm text-ink/70 last:border-b-0">
          {data.name} has no subject list yet.{" "}
          <Link href="/admin/academics?tab=classes" className={LINK}>
            Choose its subjects in Academics
          </Link>{" "}
          to see which still need a teacher.
        </p>
      ) : null}
      {data.subjects.length ? (
        <>
          <ul className="divide-y divide-rule sm:hidden" aria-label="Subjects">
            {data.subjects.map((subject) => (
              <li key={subject.id} className="flex items-start justify-between gap-4 p-4 text-sm">
                <div className="min-w-0">
                  <h3 className="font-heading text-base font-semibold">{subject.name}</h3>
                  {offList(subject) ? <OffListNote /> : null}
                  <div className="mt-1">
                    <Teachers subject={subject} single={single} />
                  </div>
                </div>
                <dl className="shrink-0 text-right">
                  <dt className="text-xs text-ink/70">Average</dt>
                  <dd className="font-mono tabular-nums">
                    <Figure value={score(subject.average)} empty="Not computed yet" dash />
                  </dd>
                  {range(subject) ? (
                    <>
                      <dt className="mt-1 text-xs text-ink/70">Lowest to highest</dt>
                      <dd className="font-mono tabular-nums">{range(subject)}</dd>
                      <dt className="sr-only">Students scored</dt>
                      <dd className="mt-1 text-xs text-ink/70">{subject.assessed_count} scored</dd>
                    </>
                  ) : null}
                </dl>
              </li>
            ))}
          </ul>
          <div className="hidden sm:block">
            <Table bare>
              <THead>
                <TR>
                  <TH>Subject</TH>
                  <TH>{single ? "Teacher" : "Teachers and arms"}</TH>
                  <TH className="text-right">Average</TH>
                  <TH className="text-right">Lowest to highest</TH>
                  <TH className="text-right">Students scored</TH>
                </TR>
              </THead>
              <TBody>
                {data.subjects.map((subject) => (
                  <TR key={subject.id} className="align-top">
                    <TH scope="row">
                      {subject.name}
                      {offList(subject) ? <OffListNote /> : null}
                    </TH>
                    <TD>
                      <Teachers subject={subject} single={single} />
                    </TD>
                    <TD className={NUM}>
                      <Figure value={score(subject.average)} empty="Not computed yet" dash />
                    </TD>
                    <TD className={`${NUM} whitespace-nowrap`}>
                      <Figure value={range(subject)} empty="Not computed yet" dash />
                    </TD>
                    <TD className={NUM}>{subject.assessed_count}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </div>
          {data.subjects.some((subject) => subject.average === null) ? (
            <DashNote>not computed yet</DashNote>
          ) : null}
        </>
      ) : null}
    </Card>
  );
}
