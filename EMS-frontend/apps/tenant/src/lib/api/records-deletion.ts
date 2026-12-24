import { apiFetch } from "@/lib/api/client";

export type DeletableRecords = "attendance" | "remarks" | "contacts";

/** One student, or (without a student) a finished term; for contacts, every student who has left. */
export type RecordsScope = { term?: string; student?: string };

export type RecordsDeletionResult = {
  what: DeletableRecords;
  dry_run: boolean;
  count: number;
  /** Contacts only: how many of them have a parent account. */
  with_account?: number;
};

/** Counts what would go, unless `dryRun` is false. */
export function deleteRecords(what: DeletableRecords, scope: RecordsScope, dryRun: boolean) {
  return apiFetch<RecordsDeletionResult>("/api/academics/records-deletion/", {
    method: "POST",
    body: { what, ...scope, dry_run: dryRun },
    auth: true,
  });
}
