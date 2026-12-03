"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  type BadgeVariant,
} from "@/components/ui";
import {
  fetchActivity,
  type ActivityArea,
  type ActivityEntry,
  type ActivityFilters,
} from "@/lib/api/audit";
import { formatApiError } from "@/lib/api/errors";
import { membershipsApi } from "@/lib/api/memberships";
import { formatDateTime } from "@/lib/format-date";

const AREAS: { value: ActivityArea; label: string; variant: BadgeVariant }[] = [
  { value: "grades", label: "Grades", variant: "info" },
  { value: "attendance", label: "Attendance", variant: "info" },
  { value: "finance", label: "Finance", variant: "warning" },
  { value: "staff", label: "Staff", variant: "danger" },
  { value: "school", label: "School", variant: "success" },
  { value: "messages", label: "Messages", variant: "default" },
  { value: "downloads", label: "Downloads", variant: "default" },
];
const AREA_BY_VALUE = Object.fromEntries(AREAS.map((a) => [a.value, a]));

function Change({ entry }: { entry: ActivityEntry }) {
  if (!entry.before && !entry.after)
    return <span className="text-ink/40">—</span>;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap font-mono text-[13px]">
      {entry.before ? (
        <span className="text-ink/60 line-through decoration-ink/40">
          {entry.before}
        </span>
      ) : null}
      {entry.before && entry.after ? (
        <span aria-label="changed to">→</span>
      ) : null}
      {entry.after ? (
        <span className="font-semibold">{entry.after}</span>
      ) : null}
    </span>
  );
}

export default function ActivityLogPage() {
  const [area, setArea] = useState<ActivityArea | "">("");
  const [actor, setActor] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [includeFirst, setIncludeFirst] = useState(false);
  const filters: ActivityFilters = {
    area,
    actor,
    from,
    to,
    include_first: includeFirst,
  };

  const staff = useQuery({
    queryKey: ["memberships", "members", "staff-for-activity"],
    queryFn: () => membershipsApi.members.list(),
  });
  const people = useMemo(
    () =>
      (staff.data ?? [])
        .filter((m) => m.role !== "parent")
        .map((m) => ({
          id: m.user,
          label: `${[m.first_name, m.last_name].filter(Boolean).join(" ") || m.email} (${m.role})`,
        }))
        .sort((a, b) => a.label.localeCompare(b.label)),
    [staff.data],
  );

  const feed = useInfiniteQuery({
    queryKey: ["audit", "activity", filters],
    queryFn: ({ pageParam }) => fetchActivity(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next,
  });
  const rows = feed.data?.pages.flatMap((p) => p.results) ?? [];
  const filtering = Boolean(area || actor || from || to);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Activity log"
        description="Who changed what, and when: score and attendance changes, payments and reversals, staff roles and access, rollovers, imports, results publishing, announcements and downloads. Entries can't be edited or deleted."
      />

      <Card>
        <CardBody className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <Label htmlFor="act-area">Area</Label>
            <Select
              id="act-area"
              value={area}
              onChange={(e) => setArea(e.target.value as ActivityArea | "")}
            >
              <option value="">Everything</option>
              {AREAS.map((a) => (
                <option key={a.value} value={a.value}>
                  {a.label}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="act-person">Person</Label>
            <Select
              id="act-person"
              value={actor}
              onChange={(e) => setActor(e.target.value)}
            >
              <option value="">Anyone</option>
              {people.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="act-from">From</Label>
            <Input
              id="act-from"
              type="date"
              value={from}
              max={to || undefined}
              onChange={(e) => setFrom(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="act-to">To</Label>
            <Input
              id="act-to"
              type="date"
              value={to}
              min={from || undefined}
              onChange={(e) => setTo(e.target.value)}
            />
          </div>
          <div className="flex items-end">
            <label className="flex cursor-pointer items-center gap-2 pb-2.5 text-sm">
              <input
                type="checkbox"
                className="h-4 w-4 accent-[var(--color-accent-1)]"
                checked={includeFirst}
                onChange={(e) => setIncludeFirst(e.target.checked)}
              />
              Include first-time marks
            </label>
          </div>
        </CardBody>
      </Card>

      {feed.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
      {feed.error ? (
        <p className="text-sm text-danger">
          {formatApiError(feed.error, "Could not load the activity log")}
        </p>
      ) : null}
      {feed.data && rows.length === 0 ? (
        <EmptyState
          headline={
            filtering ? "Nothing matches these filters" : "No activity yet"
          }
          body={
            filtering
              ? "Try a wider date range, another area or anyone."
              : "Changes to scores, attendance, money, staff and school setup will show here."
          }
        />
      ) : null}

      {rows.length > 0 ? (
        <Card>
          <div className="overflow-x-auto">
            <Table>
              <THead>
                <TR>
                  <TH>When</TH>
                  <TH>Who</TH>
                  <TH>What</TH>
                  <TH>Change</TH>
                  <TH>
                    <span className="sr-only">Open</span>
                  </TH>
                </TR>
              </THead>
              <TBody>
                {rows.map((entry) => {
                  const a = AREA_BY_VALUE[entry.area];
                  return (
                    <TR key={entry.id}>
                      <TD className="whitespace-nowrap align-top text-sm">
                        {formatDateTime(entry.at)}
                      </TD>
                      <TD className="align-top text-sm">
                        {entry.actor ? (
                          <>
                            <span className="block font-semibold">
                              {entry.actor.name || entry.actor.email}
                            </span>
                            {entry.actor.name ? (
                              <span className="block text-xs text-ink/60">
                                {entry.actor.email}
                              </span>
                            ) : null}
                          </>
                        ) : (
                          <span className="text-ink/60">System</span>
                        )}
                      </TD>
                      <TD className="align-top">
                        <span className="flex flex-wrap items-center gap-2">
                          {a ? (
                            <Badge variant={a.variant}>{a.label}</Badge>
                          ) : null}
                          <span className="font-semibold">
                            {entry.action_label}
                          </span>
                        </span>
                        {entry.summary ? (
                          <span className="mt-1 block text-sm text-ink/80">
                            {entry.summary}
                          </span>
                        ) : null}
                      </TD>
                      <TD className="align-top">
                        <Change entry={entry} />
                      </TD>
                      <TD className="align-top">
                        {entry.link ? (
                          <Link
                            href={entry.link.href}
                            className="whitespace-nowrap text-sm font-semibold text-accent-1 underline underline-offset-4 hover:no-underline"
                          >
                            {entry.link.label} →
                          </Link>
                        ) : null}
                      </TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
          </div>
        </Card>
      ) : null}

      {feed.hasNextPage ? (
        <div className="flex justify-center">
          <Button
            variant="secondary"
            onClick={() => void feed.fetchNextPage()}
            disabled={feed.isFetchingNextPage}
          >
            {feed.isFetchingNextPage ? "Loading…" : "Show older"}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
