"use client";

import { useQuery } from "@tanstack/react-query";
import { Badge, Card, CardBody, CardHeader, CardTitle, EmptyState, PageHeader } from "@/components/ui";
import { CalendarLegend, TermMonths } from "@/components/calendar/TermMonths";
import { calendarApi } from "@/lib/api/calendar";
import { formatApiError } from "@/lib/api/errors";
import { formatDay } from "@/lib/format-date";

function today() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function ParentCalendarPage() {
  const cal = useQuery({ queryKey: ["calendar", "current"], queryFn: () => calendarApi.term() });
  const data = cal.data;
  const now = today();
  const upcoming = (data?.events ?? []).filter((e) => e.end_date >= now);

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6">
      <PageHeader
        title="School calendar"
        description={
          data
            ? `${data.term.label}: ${formatDay(data.term.start_date)} – ${formatDay(data.term.end_date)}`
            : "Holidays, mid-term break and school events this term"
        }
      />

      {cal.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
      {cal.error ? (
        <EmptyState
          headline="No calendar right now"
          body={formatApiError(cal.error, "The school hasn't started a term yet.")}
        />
      ) : null}

      {data ? (
        <>
          <Card>
            <CardHeader>
              <CardTitle as="h2">Coming up</CardTitle>
            </CardHeader>
            <CardBody>
              {upcoming.length === 0 ? (
                <p className="text-sm text-ink/70">Nothing else on the calendar this term.</p>
              ) : (
                <ul className="divide-y divide-ink/10">
                  {upcoming.map((e) => (
                    <li key={e.id} className="flex flex-wrap items-baseline justify-between gap-2 py-3">
                      <div>
                        <p className="font-semibold">{e.title}</p>
                        <p className="text-sm text-ink/70">
                          {e.start_date === e.end_date
                            ? formatDay(e.start_date)
                            : `${formatDay(e.start_date)} – ${formatDay(e.end_date)}`}
                          {e.closes_school ? " · No school" : ""}
                        </p>
                        {e.notes ? <p className="text-sm text-ink/70">{e.notes}</p> : null}
                      </div>
                      <Badge variant={e.closes_school ? "warning" : "info"}>{e.kind_label}</Badge>
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>

          <section className="space-y-3" aria-labelledby="term-months-title">
            <h2 id="term-months-title" className="font-heading text-lg font-bold tracking-tight">
              Month by month
            </h2>
            <CalendarLegend />
            <TermMonths
              start={data.term.start_date}
              end={data.term.end_date}
              events={data.events}
              hideBefore={now <= data.term.end_date ? now : undefined}
            />
          </section>
        </>
      ) : null}
    </div>
  );
}
