"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Badge, Card, CardBody, EmptyState } from "@/components/ui";
import { announcementsApi, type ParentAnnouncement } from "@/lib/api/communications";
import { formatApiError } from "@/lib/api/errors";
import { formatDay } from "@/lib/format-date";

function AnnouncementCard({ item, clamp }: { item: ParentAnnouncement; clamp?: boolean }) {
  return (
    <Card>
      <CardBody className="space-y-2">
        <div className="flex flex-wrap items-center gap-2 text-sm text-ink/70">
          <span>{formatDay(item.sent_at)}</span>
          {item.audience !== "school" ? <Badge>{`For ${item.audience_label}`}</Badge> : null}
        </div>
        <h3
          className="text-lg font-bold leading-snug"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          {item.title}
        </h3>
        <p className={clamp ? "line-clamp-3 whitespace-pre-line" : "whitespace-pre-line"}>
          {item.body}
        </p>
      </CardBody>
    </Card>
  );
}

/** School notices for the parent's children, newest first. */
export function AnnouncementList({ limit }: { limit?: number }) {
  const items = useQuery({
    queryKey: ["parent", "announcements"],
    queryFn: announcementsApi.mine,
  });

  if (items.isLoading) return <p className="text-sm text-ink/70">Loading notices…</p>;
  if (items.error)
    return (
      <p className="text-sm text-danger-ink">
        {formatApiError(items.error, "Could not load school notices")}
      </p>
    );
  const all = items.data ?? [];

  if (limit !== undefined) {
    if (all.length === 0) return null;
    const shown = all.slice(0, limit);
    return (
      <section className="space-y-3" aria-labelledby="home-notices">
        <div className="flex items-baseline justify-between gap-3">
          <h2
            id="home-notices"
            className="text-lg font-bold tracking-tight"
            style={{ fontFamily: "var(--font-heading)" }}
          >
            School notices
          </h2>
          {all.length > shown.length ? (
            <Link
              href="/parent/announcements"
              className="text-sm font-semibold text-accent-1 underline underline-offset-4"
            >
              See all {all.length}
            </Link>
          ) : null}
        </div>
        {shown.map((item) => (
          <AnnouncementCard key={item.id} item={item} clamp />
        ))}
      </section>
    );
  }

  if (all.length === 0)
    return (
      <EmptyState
        headline="No notices yet"
        body="When the school sends a notice to your child's class, it shows up here."
      />
    );
  return (
    <div className="space-y-3">
      {all.map((item) => (
        <AnnouncementCard key={item.id} item={item} />
      ))}
    </div>
  );
}
