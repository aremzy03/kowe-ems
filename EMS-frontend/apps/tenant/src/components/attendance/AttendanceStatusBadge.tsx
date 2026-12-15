import { Badge, type BadgeVariant } from "@/components/ui";
import type { AttendanceStatus } from "@/lib/api/attendance";

const STATUS_META: Record<
  AttendanceStatus,
  { label: string; variant: BadgeVariant }
> = {
  present: { label: "Present", variant: "success" },
  absent: { label: "Absent", variant: "danger" },
  late: { label: "Late", variant: "warning" },
  excused: { label: "Excused", variant: "info" },
};

export function AttendanceStatusBadge({
  status,
}: {
  status: string | null | undefined;
}) {
  const key = status as AttendanceStatus;
  const meta = STATUS_META[key];
  if (!meta) {
    return <Badge variant="default">{status || "Unknown"}</Badge>;
  }
  return <Badge variant={meta.variant}>{meta.label}</Badge>;
}

/** Mark-entry status for admin overview (date mode). */
export function MarkEntryStatusBadge({
  status,
}: {
  status: string | null | undefined;
}) {
  const map: Record<string, { label: string; variant: BadgeVariant }> = {
    complete: { label: "Complete", variant: "success" },
    partial: { label: "Partial", variant: "warning" },
    pending: { label: "Pending", variant: "danger" },
    empty: { label: "Empty", variant: "default" },
  };
  const meta = status ? map[status] : undefined;
  if (!meta) {
    return <Badge variant="default">{status || "—"}</Badge>;
  }
  return <Badge variant={meta.variant}>{meta.label}</Badge>;
}

const TERM_STATUS_META: Record<string, { label: string; variant: BadgeVariant }> = {
  up_to_date: { label: "Up to date", variant: "success" },
  behind: { label: "Behind", variant: "warning" },
  pending: { label: "No marks", variant: "danger" },
  not_due: { label: "Not due", variant: "default" },
  empty: { label: "No students", variant: "default" },
};

/** A class's register for the term so far (admin overview, term mode). */
export function TermMarkStatusBadge({
  status,
}: {
  status: string | null | undefined;
}) {
  const meta = status ? TERM_STATUS_META[status] : undefined;
  if (!meta) {
    return <Badge variant="default">{status || "—"}</Badge>;
  }
  return <Badge variant={meta.variant}>{meta.label}</Badge>;
}
