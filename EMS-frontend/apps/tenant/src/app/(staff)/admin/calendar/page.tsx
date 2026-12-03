"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  Input,
  KpiCard,
  Label,
  PageHeader,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Modal, Toast } from "@/components/ui/client";
import { CalendarLegend, TermMonths } from "@/components/calendar/TermMonths";
import { academicsApi, currentTerm } from "@/lib/api/academics";
import {
  calendarApi,
  KIND_LABEL,
  type CalendarEvent,
  type CalendarEventInput,
  type CalendarKind,
} from "@/lib/api/calendar";
import { formatApiError } from "@/lib/api/errors";
import { formatDay } from "@/lib/format-date";

type Draft = {
  id?: string;
  title: string;
  kind: CalendarKind;
  start_date: string;
  end_date: string;
  notes: string;
};

const EMPTY: Draft = { title: "", kind: "holiday", start_date: "", end_date: "", notes: "" };

function dateRange(e: { start_date: string; end_date: string }) {
  return e.start_date === e.end_date
    ? formatDay(e.start_date)
    : `${formatDay(e.start_date)} – ${formatDay(e.end_date)}`;
}

function plural(n: number, word: string) {
  return `${n} ${n === 1 ? word : `${word}s`}`;
}

export default function AdminCalendarPage() {
  const qc = useQueryClient();
  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: academicsApi.terms.list });
  const [termId, setTermId] = useState("");
  useEffect(() => {
    if (!termId && terms.data?.length) setTermId(currentTerm(terms.data)?.id ?? terms.data[0].id);
  }, [termId, terms.data]);

  const cal = useQuery({
    queryKey: ["calendar", termId],
    queryFn: () => calendarApi.term(termId),
    enabled: Boolean(termId),
  });

  const [draft, setDraft] = useState<Draft | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<CalendarEvent | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["calendar"] });
    void qc.invalidateQueries({ queryKey: ["academics", "terms"] });
    void qc.invalidateQueries({ queryKey: ["attendance"] });
  };

  const save = useMutation({
    mutationFn: (d: Draft) => {
      const body: CalendarEventInput = {
        title: d.title.trim(),
        kind: d.kind,
        start_date: d.start_date,
        end_date: d.end_date || d.start_date,
        notes: d.notes.trim(),
      };
      return d.id ? calendarApi.update(d.id, body) : calendarApi.create(body);
    },
    onSuccess: (saved, d) => {
      setDraft(null);
      refresh();
      setToast(
        `${d.id ? "Updated" : "Added"} “${saved.title}”.` +
          (saved.closes_school ? ` ${plural(saved.school_days_closed, "school day")} closed.` : ""),
      );
    },
  });

  const remove = useMutation({
    mutationFn: (e: CalendarEvent) => calendarApi.remove(e.id),
    onSuccess: (_, e) => {
      setConfirmDelete(null);
      setDraft(null);
      refresh();
      setToast(`Removed “${e.title}”.`);
    },
  });

  const clearOverride = useMutation({
    mutationFn: () => academicsApi.terms.update(termId, { total_school_days: null }),
    onSuccess: () => {
      refresh();
      setToast("Now using the calendar count.");
    },
  });

  const data = cal.data;
  const days = data?.school_days;
  const valid = Boolean(
    draft && draft.title.trim() && draft.start_date && (!draft.end_date || draft.end_date >= draft.start_date),
  );

  return (
    <div className="space-y-6">
      <PageHeader
        title="School calendar"
        description="Holidays, mid-term breaks and closures. Closed days aren't school days: attendance can't be taken on them and they don't count in attendance figures. Parents see this calendar in their app."
        actions={
          <Button size="sm" onClick={() => setDraft({ ...EMPTY })} disabled={!data}>
            Add to calendar
          </Button>
        }
      />

      <Card>
        <CardBody className="flex flex-wrap items-end gap-3">
          <div className="min-w-[14rem]">
            <Label htmlFor="cal-term">Term</Label>
            <Select id="cal-term" value={termId} onChange={(e) => setTermId(e.target.value)}>
              {(terms.data ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {[t.session_name, t.name].filter(Boolean).join(" · ")} term{t.is_active ? " (current)" : ""}
                </option>
              ))}
            </Select>
          </div>
          {data ? (
            <p className="pb-2 text-sm text-ink/70">
              {formatDay(data.term.start_date)} – {formatDay(data.term.end_date)}
            </p>
          ) : null}
        </CardBody>
      </Card>

      {terms.data && terms.data.length === 0 ? (
        <EmptyState headline="No terms yet" body="Create a session and its terms in Academics first." />
      ) : null}
      {cal.error ? (
        <p className="text-sm text-danger">{formatApiError(cal.error, "Could not load the calendar")}</p>
      ) : null}

      {days ? (
        <div className="grid gap-3 sm:grid-cols-3">
          <KpiCard
            label="School days"
            value={String(days.effective)}
            delta={days.override ? "Typed in Academics" : "From the calendar"}
          />
          <KpiCard label="Weekdays in term" value={String(days.weekdays)} />
          <KpiCard label="Closed weekdays" value={String(days.closed_weekdays)} tone="coral" />
        </div>
      ) : null}
      {days?.override ? (
        <div className="flex flex-wrap items-center gap-3 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-4 py-3 text-sm">
          <p className="flex-1">
            Attendance uses the number typed in Academics (<strong>{days.override}</strong>). The calendar
            gives <strong>{days.calculated}</strong>.
          </p>
          <Button size="sm" variant="secondary" disabled={clearOverride.isPending} onClick={() => clearOverride.mutate()}>
            Use the calendar count
          </Button>
        </div>
      ) : null}

      {data ? (
        <>
          <div className="space-y-3">
            <CalendarLegend />
            <TermMonths
              start={data.term.start_date}
              end={data.term.end_date}
              events={data.events}
              onDayClick={(day) => setDraft({ ...EMPTY, start_date: day, end_date: day })}
              onEventClick={(e) =>
                setDraft({ id: e.id, title: e.title, kind: e.kind, start_date: e.start_date, end_date: e.end_date, notes: e.notes })
              }
            />
            <p className="text-xs text-ink/60">Click a day to add an entry, or an entry to change it.</p>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>This term</CardTitle>
            </CardHeader>
            {data.events.length === 0 ? (
              <CardBody>
                <p className="text-sm text-ink/70">
                  Nothing on the calendar yet. Add public holidays and the mid-term break so school days
                  and attendance are right.
                </p>
              </CardBody>
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <THead>
                    <TR>
                      <TH>Dates</TH>
                      <TH>What</TH>
                      <TH>Type</TH>
                      <TH>School days closed</TH>
                      <TH>
                        <span className="sr-only">Actions</span>
                      </TH>
                    </TR>
                  </THead>
                  <TBody>
                    {data.events.map((e) => (
                      <TR key={e.id}>
                        <TD className="whitespace-nowrap">{dateRange(e)}</TD>
                        <TD>
                          <span className="font-semibold">{e.title}</span>
                          {e.notes ? <span className="block text-sm text-ink/70">{e.notes}</span> : null}
                        </TD>
                        <TD>
                          <Badge variant={e.closes_school ? "warning" : "info"}>{e.kind_label}</Badge>
                        </TD>
                        <TD>{e.closes_school ? e.school_days_closed : "—"}</TD>
                        <TD className="whitespace-nowrap text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() =>
                              setDraft({ id: e.id, title: e.title, kind: e.kind, start_date: e.start_date, end_date: e.end_date, notes: e.notes })
                            }
                          >
                            Edit
                          </Button>
                          <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(e)}>
                            Remove
                          </Button>
                        </TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              </div>
            )}
          </Card>
        </>
      ) : null}

      <Modal
        open={draft !== null}
        onClose={() => !save.isPending && setDraft(null)}
        title={draft?.id ? "Change calendar entry" : "Add to calendar"}
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setDraft(null)} disabled={save.isPending}>
              Cancel
            </Button>
            <Button size="sm" disabled={!valid || save.isPending} onClick={() => draft && save.mutate(draft)}>
              {save.isPending ? "Saving…" : draft?.id ? "Save changes" : "Add"}
            </Button>
          </>
        }
      >
        {draft ? (
          <div className="space-y-4 text-sm">
            <div>
              <Label htmlFor="ev-title">Name</Label>
              <Input
                id="ev-title"
                value={draft.title}
                maxLength={120}
                placeholder="e.g. Independence Day"
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              />
            </div>
            <div>
              <Label htmlFor="ev-kind">Type</Label>
              <Select id="ev-kind" value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value as CalendarKind })}>
                {(Object.keys(KIND_LABEL) as CalendarKind[]).map((k) => (
                  <option key={k} value={k}>
                    {KIND_LABEL[k]}
                  </option>
                ))}
              </Select>
              <p className="mt-1 text-xs text-ink/60">
                {draft.kind === "event"
                  ? "School stays open; this only shows on the calendar."
                  : "School is closed: these days don't count as school days."}
              </p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <Label htmlFor="ev-start">First day</Label>
                <Input
                  id="ev-start"
                  type="date"
                  value={draft.start_date}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      start_date: e.target.value,
                      end_date: !draft.end_date || draft.end_date < e.target.value ? e.target.value : draft.end_date,
                    })
                  }
                />
              </div>
              <div>
                <Label htmlFor="ev-end">Last day</Label>
                <Input
                  id="ev-end"
                  type="date"
                  value={draft.end_date}
                  min={draft.start_date || undefined}
                  onChange={(e) => setDraft({ ...draft, end_date: e.target.value })}
                />
              </div>
            </div>
            <div>
              <Label htmlFor="ev-notes">Notes (optional)</Label>
              <Input
                id="ev-notes"
                value={draft.notes}
                maxLength={300}
                onChange={(e) => setDraft({ ...draft, notes: e.target.value })}
              />
            </div>
            {save.isError ? <p className="text-danger">{formatApiError(save.error, "Could not save")}</p> : null}
            {draft.id ? (
              <div className="border-t border-ink/15 pt-3">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    const ev = data?.events.find((x) => x.id === draft.id);
                    if (ev) setConfirmDelete(ev);
                  }}
                >
                  Remove this entry
                </Button>
              </div>
            ) : null}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={confirmDelete !== null}
        onClose={() => !remove.isPending && setConfirmDelete(null)}
        title="Remove from calendar?"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setConfirmDelete(null)} disabled={remove.isPending}>
              Keep it
            </Button>
            <Button
              variant="destructive"
              size="sm"
              disabled={remove.isPending}
              onClick={() => confirmDelete && remove.mutate(confirmDelete)}
            >
              {remove.isPending ? "Removing…" : "Remove"}
            </Button>
          </>
        }
      >
        {confirmDelete ? (
          <p className="text-sm">
            “{confirmDelete.title}” ({dateRange(confirmDelete)}) will come off the calendar.
            {confirmDelete.closes_school
              ? ` Its ${plural(confirmDelete.school_days_closed, "day")} become school days again, and any attendance already marked on them counts again.`
              : ""}
          </p>
        ) : null}
      </Modal>

      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
