import type { ReactNode } from "react";
import Link from "next/link";
import { TermMarkStatusBadge } from "@/components/attendance/AttendanceStatusBadge";
import { Card, CardHeader, CardTitle, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import type { ClassArm, ClassOverview } from "@/lib/api/classes";
import { formatShortDay } from "@/lib/format-date";
import { Figure, percent, ResultsStatusBadge, score } from "./figures";

const NUM = "text-right font-mono tabular-nums";
const LINK = "font-medium underline underline-offset-2";

function FormTeacher({ arm, term }: { arm: ClassArm; term: string }) {
  if (arm.form_teacher) return <>{arm.form_teacher.name}</>;
  if (!arm.students) return <span className="text-ink/70">None yet</span>;
  return (
    <Link href={`/admin/assignments?tab=form&term=${term}`} className={LINK}>
      Assign a form teacher
    </Link>
  );
}

function Results({ arm, href, name }: { arm: ClassArm; href: string; name: string }) {
  return (
    <span className="flex flex-col items-start gap-1">
      <ResultsStatusBadge status={arm.results_status} />
      <Link href={href} aria-label={`Open results for ${name}`} className={`py-1 ${LINK}`}>
        Open results
      </Link>
    </span>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-ink/70">{label}</dt>
      <dd className="mt-0.5 text-sm [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

/** The page's working sheet: every arm of the class, side by side. */
export function ClassArms({ data }: { data: ClassOverview }) {
  const term = data.term.id;
  const registers = (arm: ClassArm) => `${arm.days_marked} of ${data.school_days_so_far}`;
  const resultsHref = (arm: ClassArm) =>
    `/admin/results?class_level=${data.id}&arm=${arm.id}&term=${term}`;

  return (
    <Card ledger className="overflow-hidden">
      <CardHeader>
        <CardTitle as="h2">Arms</CardTitle>
      </CardHeader>
      {data.arms.length === 0 ? (
        <p className="p-5 text-sm text-ink/70">
          {data.name} has no arms yet.{" "}
          <Link href="/admin/academics?tab=classes" className={LINK}>
            Add one in Academics
          </Link>
          , then place students in it.
        </p>
      ) : (
        <>
          {/* Eight columns need a wide screen; below that, one block per arm. */}
          <ul className="divide-y divide-rule xl:hidden" aria-label="Arms">
            {data.arms.map((arm) => (
              <li key={arm.id} className="p-4">
                <h3 className="font-heading font-semibold">
                  {data.name} {arm.name}
                </h3>
                <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                  <Fact label="Form teacher">
                    <FormTeacher arm={arm} term={term} />
                  </Fact>
                  <Fact label="Students">
                    <span className="font-mono tabular-nums">{arm.students}</span>
                  </Fact>
                  <Fact label="Attendance">
                    <span className="font-mono tabular-nums">
                      <Figure value={percent(arm.attendance_rate)} empty="Not marked yet" />
                    </span>
                  </Fact>
                  <Fact label="Registers taken">
                    <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="font-mono tabular-nums">{registers(arm)}</span>
                      <TermMarkStatusBadge status={arm.register_status} />
                    </span>
                  </Fact>
                  <Fact label="Average">
                    <span className="font-mono tabular-nums">
                      <Figure value={score(arm.average)} empty="Not computed yet" />
                    </span>
                  </Fact>
                  <Fact label="Results">
                    <Results arm={arm} href={resultsHref(arm)} name={`${data.name} ${arm.name}`} />
                  </Fact>
                </dl>
              </li>
            ))}
          </ul>
          <div className="hidden xl:block">
            <Table bare>
              <THead>
                <TR>
                  <TH>Arm</TH>
                  <TH>Form teacher</TH>
                  <TH className="text-right">Students</TH>
                  <TH className="text-right">Attendance</TH>
                  <TH className="text-right">Registers taken</TH>
                  <TH>Register</TH>
                  <TH className="text-right">Average</TH>
                  <TH>Results</TH>
                </TR>
              </THead>
              <TBody>
                {data.arms.map((arm) => (
                  <TR key={arm.id} className="align-top">
                    <TH scope="row" className="whitespace-nowrap text-left">
                      {data.name} {arm.name}
                    </TH>
                    <TD>
                      <FormTeacher arm={arm} term={term} />
                    </TD>
                    <TD className={NUM}>{arm.students}</TD>
                    <TD className={NUM}>
                      <Figure value={percent(arm.attendance_rate)} empty="Not marked yet" />
                    </TD>
                    <TD
                      className={`${NUM} whitespace-nowrap`}
                      title={arm.last_marked_date ? `Last taken ${formatShortDay(arm.last_marked_date)}` : undefined}
                    >
                      {registers(arm)}
                    </TD>
                    <TD>
                      <TermMarkStatusBadge status={arm.register_status} />
                    </TD>
                    <TD className={NUM}>
                      <Figure value={score(arm.average)} empty="Not computed yet" />
                    </TD>
                    <TD>
                      <Results arm={arm} href={resultsHref(arm)} name={`${data.name} ${arm.name}`} />
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </div>
        </>
      )}
    </Card>
  );
}
