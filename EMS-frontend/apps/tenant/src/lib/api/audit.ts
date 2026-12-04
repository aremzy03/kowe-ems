import { apiFetch } from "@/lib/api/client";

export type ActivityArea =
  | "grades"
  | "attendance"
  | "finance"
  | "staff"
  | "school"
  | "messages"
  | "downloads";

export type ActivityEntry = {
  id: string;
  area: ActivityArea;
  action: string;
  action_label: string;
  actor: { id: string; name: string; email: string } | null;
  at: string;
  summary: string;
  before: string | null;
  after: string | null;
  link: { href: string; label: string } | null;
};

export type ActivityFilters = {
  area?: ActivityArea | "";
  actor?: string;
  from?: string;
  to?: string;
  include_first?: boolean;
};

export type ActivityPage = { results: ActivityEntry[]; next: string | null };

/** One page of the admin activity log, newest first; pass `next` as `before`. */
export function fetchActivity(filters: ActivityFilters, before?: string | null) {
  const q = new URLSearchParams();
  if (filters.area) q.set("area", filters.area);
  if (filters.actor) q.set("actor", filters.actor);
  if (filters.from) q.set("from", filters.from);
  if (filters.to) q.set("to", filters.to);
  if (filters.include_first) q.set("include_first", "true");
  if (before) q.set("before", before);
  const qs = q.toString();
  return apiFetch<ActivityPage>(`/api/audit/activity/${qs ? `?${qs}` : ""}`, { auth: true });
}
