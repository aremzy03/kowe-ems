import { apiFetch } from "@/lib/api/client";

export type CalendarKind = "holiday" | "midterm" | "closure" | "event";

export type CalendarEvent = {
  id: string;
  title: string;
  kind: CalendarKind;
  kind_label: string;
  start_date: string;
  end_date: string;
  notes: string;
  closes_school: boolean;
  /** Weekdays this entry closes (0 for events). */
  school_days_closed: number;
  created_at: string;
};

export type SchoolDays = {
  /** What attendance and report cards use: the override, or the calculated count. */
  effective: number;
  calculated: number;
  override: number | null;
  weekdays: number;
  closed_weekdays: number;
};

export type TermCalendar = {
  term: { id: string; label: string; start_date: string; end_date: string; is_active: boolean };
  school_days: SchoolDays;
  events: CalendarEvent[];
  closed_dates: string[];
};

export type CalendarEventInput = {
  title: string;
  kind: CalendarKind;
  start_date: string;
  end_date?: string;
  notes?: string;
};

export const KIND_LABEL: Record<CalendarKind, string> = {
  holiday: "Public holiday",
  midterm: "Mid-term break",
  closure: "School closed",
  event: "Event (school open)",
};

export const calendarApi = {
  term: (termId?: string) =>
    apiFetch<TermCalendar>(
      `/api/academics/calendar/${termId ? `?term=${encodeURIComponent(termId)}` : ""}`,
      { auth: true },
    ),
  create: (body: CalendarEventInput) =>
    apiFetch<CalendarEvent>("/api/academics/calendar-events/", { method: "POST", auth: true, body }),
  update: (id: string, body: Partial<CalendarEventInput>) =>
    apiFetch<CalendarEvent>(`/api/academics/calendar-events/${id}/`, {
      method: "PATCH",
      auth: true,
      body,
    }),
  remove: (id: string) =>
    apiFetch<void>(`/api/academics/calendar-events/${id}/`, { method: "DELETE", auth: true }),
};
