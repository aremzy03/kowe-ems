"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { ConfirmDeleteModal } from "@/components/ui/client";
import {
  deleteRecords,
  type DeletableRecords,
  type RecordsDeletionResult,
  type RecordsScope,
} from "@/lib/api/records-deletion";
import { formatApiError } from "@/lib/api/errors";

const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

const TEXT: Record<DeletableRecords, { button: string; none: string; what: (r: RecordsDeletionResult) => string; effect: string }> = {
  attendance: {
    button: "Delete attendance",
    none: "There is no attendance to delete.",
    what: (r) => plural(r.count, "attendance mark"),
    effect: "Report cards will no longer show it.",
  },
  remarks: {
    button: "Delete remarks",
    none: "There are no remarks to delete.",
    what: (r) => plural(r.count, "remark"),
    effect: "This includes notes on the register. Report cards will no longer show them. Marks stay.",
  },
  contacts: {
    button: "Delete parent contacts",
    none: "There are no parent contacts to delete.",
    what: (r) => plural(r.count, "parent contact"),
    effect: "Contacts who also have a child still here are kept.",
  },
};

/**
 * Counts first, then asks. `where` finishes "Delete 120 remarks …",
 * e.g. "for Ada Obi" or "from 2025/2026 · 1st term".
 */
export function DeleteRecordsButton({
  what,
  scope,
  where,
  disabled,
  onDone,
}: {
  what: DeletableRecords;
  scope: RecordsScope;
  where: string;
  disabled?: boolean;
  onDone: (message: string) => void;
}) {
  const queryClient = useQueryClient();
  const text = TEXT[what];
  const [found, setFound] = useState<RecordsDeletionResult | null>(null);

  const count = useMutation({
    mutationFn: () => deleteRecords(what, scope, true),
    onSuccess: (result) => (result.count ? setFound(result) : onDone(text.none)),
  });
  const remove = useMutation({
    mutationFn: () => deleteRecords(what, scope, false),
    onSuccess: (result) => {
      setFound(null);
      onDone(`Deleted ${text.what(result)}.`);
      void queryClient.invalidateQueries();
    },
  });

  const accounts = found?.with_account ?? 0;
  return (
    <div>
      <Button
        variant="secondary"
        size="sm"
        disabled={disabled || count.isPending}
        onClick={() => {
          remove.reset();
          count.mutate();
        }}
      >
        {count.isPending ? "Checking…" : text.button}
      </Button>
      {count.isError ? (
        <p role="alert" className="mt-1 text-sm text-danger-ink">
          {formatApiError(count.error, "Could not check the records")}
        </p>
      ) : null}
      <ConfirmDeleteModal
        open={found !== null}
        onClose={() => !remove.isPending && setFound(null)}
        onConfirm={() => remove.mutate()}
        title={found ? `Delete ${text.what(found)} ${where}?` : ""}
        description={[
          "This cannot be undone.",
          text.effect,
          accounts
            ? `${plural(accounts, "parent has an account", "parents have accounts")} and will lose access to this school.`
            : "",
        ]
          .filter(Boolean)
          .join(" ")}
        pending={remove.isPending}
        error={remove.isError ? formatApiError(remove.error, "Could not delete the records") : null}
      />
    </div>
  );
}
