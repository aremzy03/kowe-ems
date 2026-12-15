"use client";

import { Suspense, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  Label,
  ListCard,
  PageHeader,
  Pager,
  Textarea,
} from "@/components/ui";
import { Modal, Toast } from "@/components/ui/client";
import { cn } from "@/lib/cn";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import {
  approvePaymentAccount,
  fetchPaymentAccounts,
  rejectPaymentAccount,
  releasePaymentAccount,
  type PaymentAccountStatus,
  type PlatformPaymentAccount,
} from "@/lib/api/platform";

type Filter = PaymentAccountStatus | "change_requested" | "all";

const BANK_FILTERS = { show: "pending_approval" };

const FILTERS: { value: Filter; label: string }[] = [
  { value: "pending_approval", label: "Pending" },
  { value: "change_requested", label: "Change requested" },
  { value: "approved", label: "Approved" },
  { value: "all", label: "All" },
];

function formatWhen(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function errorText(err: unknown, fallback: string) {
  if (err instanceof ApiRequestError) {
    const mapped = mapDrfErrors(err.data);
    return mapped.form ?? Object.values(mapped.fields)[0] ?? err.message;
  }
  return err instanceof Error ? err.message : fallback;
}

function StatusBadge({ account }: { account: PlatformPaymentAccount }) {
  const status = account.approval_status;
  if (status === "approved" && account.change_released_at) {
    return <Badge variant="warning">Being replaced</Badge>;
  }
  if (status === "approved" && account.change_requested_at) {
    return <Badge variant="warning">Change requested</Badge>;
  }
  return status === "approved" ? (
    <Badge variant="success">Approved</Badge>
  ) : (
    <Badge variant="warning">Pending</Badge>
  );
}

/** The comparison an operator makes before approving: school vs bank name. */
function NameCheck({ account }: { account: PlatformPaymentAccount }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="rounded-[var(--radius-nb-sm)] border border-ink/30 bg-paper p-3">
        <p className="text-xs font-medium uppercase tracking-wide text-ink/60">School</p>
        <p className="mt-1 break-words font-semibold">{account.school_name}</p>
      </div>
      <div className="rounded-[var(--radius-nb-sm)] border border-ink/30 bg-paper p-3">
        <p className="text-xs font-medium uppercase tracking-wide text-ink/60">
          Name on bank account
        </p>
        <p className="mt-1 break-words font-semibold">{account.account_name}</p>
      </div>
    </div>
  );
}

export default function BankAccountsPage() {
  return (
    <Suspense fallback={<p className="text-sm text-ink/70">Loading bank accounts…</p>}>
      <BankAccountsInner />
    </Suspense>
  );
}

function BankAccountsInner() {
  const queryClient = useQueryClient();
  const list = useListParams({ defaults: BANK_FILTERS });
  const filter: Filter = FILTERS.some((f) => f.value === list.filters.show)
    ? (list.filters.show as Filter)
    : "pending_approval";
  const setFilter = (next: Filter) => list.setFilter("show", next);
  const [approving, setApproving] = useState<PlatformPaymentAccount | null>(null);
  const [rejecting, setRejecting] = useState<PlatformPaymentAccount | null>(null);
  const [releasing, setReleasing] = useState<PlatformPaymentAccount | null>(null);
  const [reason, setReason] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // "Change requested" filters on the server, so paging stays honest.
  const accountsQuery = useQuery({
    queryKey: ["platform", "payment-accounts", "page", filter, list.page],
    queryFn: () =>
      fetchPaymentAccounts(
        filter === "all"
          ? { page: list.page }
          : filter === "change_requested"
            ? { status: "approved", change_requested: true, page: list.page }
            : { status: filter, page: list.page },
      ),
    placeholderData: keepPreviousData,
  });
  const { data, isLoading, error } = accountsQuery;
  useClampPage(list, accountsQuery);
  const accounts = data?.results ?? [];

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ["platform", "payment-accounts"] });
  }

  function closeDialogs() {
    setApproving(null);
    setRejecting(null);
    setReleasing(null);
    setReason("");
    setActionError(null);
  }

  const approve = useMutation({
    mutationFn: (account: PlatformPaymentAccount) => approvePaymentAccount(account.schema_name),
    onSuccess: (_data, account) => {
      closeDialogs();
      setToast(
        account.replaces
          ? `Approved. ${account.school_name}'s fees now settle to the new account.`
          : `Approved. Online payments are on for ${account.school_name}.`,
      );
      refresh();
    },
    onError: (err) => setActionError(errorText(err, "Approval failed")),
  });

  const reject = useMutation({
    mutationFn: (args: { account: PlatformPaymentAccount; reason: string }) =>
      rejectPaymentAccount(args.account.schema_name, args.reason),
    onSuccess: (_data, args) => {
      closeDialogs();
      setToast(`Rejected. ${args.account.school_name}'s admins have been emailed.`);
      refresh();
    },
    onError: (err) => setActionError(errorText(err, "Rejection failed")),
  });

  const release = useMutation({
    mutationFn: (account: PlatformPaymentAccount) => releasePaymentAccount(account.schema_name),
    onSuccess: (_data, account) => {
      closeDialogs();
      setToast(`Released. ${account.school_name}'s admins were asked to add the new account.`);
      refresh();
    },
    onError: (err) => setActionError(errorText(err, "Release failed")),
  });

  const busy = approve.isPending || reject.isPending || release.isPending;

  return (
    <div>
      <PageHeader
        title="Bank accounts"
        description="Settlement accounts schools submit for online fee payments. A school's first account turns online payments on when approved; a replacement takes over from the current account."
      />

      <div className="mb-5 flex flex-wrap gap-1" role="tablist" aria-label="Filter by status">
        {FILTERS.map((item) => {
          const active = item.value === filter;
          return (
            <button
              key={item.value}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setFilter(item.value)}
              className={cn(
                "rounded-[var(--radius-nb-sm)] border px-3 py-1.5 text-sm",
                active
                  ? "border-ink bg-paper-card font-semibold text-ink shadow-nb-sm"
                  : "border-transparent font-medium text-ink/65 hover:bg-paper-tint/70 hover:text-ink",
              )}
              style={{ fontFamily: "var(--font-heading)" }}
            >
              {item.label}
            </button>
          );
        })}
      </div>

      {isLoading ? <p className="text-sm text-ink/70">Loading bank accounts…</p> : null}
      {error ? <p className="text-sm text-danger-ink">{errorText(error, "Failed to load")}</p> : null}

      {data && accounts.length === 0 ? (
        <EmptyState
          headline={
            filter === "pending_approval" || filter === "change_requested"
              ? "Nothing to review"
              : "No bank accounts"
          }
          body={
            filter === "change_requested"
              ? "Schools that ask to change an approved account appear here."
              : filter === "pending_approval"
              ? "Accounts appear here when a school admin submits bank details."
              : "No school has submitted bank details yet."
          }
          aside={null}
        />
      ) : null}

      {accounts.length > 0 ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {accounts.map((account) => {
            const pending = account.approval_status === "pending_approval";
            return (
              <ListCard
                key={`${account.schema_name}-${account.id}`}
                title={account.school_name}
                meta={
                  pending
                    ? `Submitted ${formatWhen(account.created_at)}`
                    : `Approved ${formatWhen(account.approved_at)}`
                }
                badge={<StatusBadge account={account} />}
                fields={[
                  { label: "Name on account", value: account.account_name },
                  { label: "Bank", value: account.bank_name },
                  {
                    label: "Account",
                    value: account.account_number || "Not on record",
                    mono: Boolean(account.account_number),
                  },
                  { label: "Subaccount", value: account.subaccount_code, mono: true },
                  { label: "Submitted by", value: account.submitted_by ?? "—" },
                  { label: "Schema", value: account.schema_name, mono: true },
                  ...(account.replaces
                    ? [
                        {
                          label: "Replaces",
                          value: `${account.replaces.bank_name} ${account.replaces.account_number} (${account.replaces.account_name})`,
                        },
                      ]
                    : []),
                  ...(account.change_requested_at
                    ? [
                        {
                          label: "Change asked",
                          value: `${formatWhen(account.change_requested_at)} by ${account.change_requested_by ?? "—"}: “${account.change_request_note ?? ""}”`,
                        },
                      ]
                    : []),
                  ...(account.change_released_at
                    ? [{ label: "Released", value: formatWhen(account.change_released_at) }]
                    : []),
                ]}
                actions={
                  pending ? (
                    <>
                      <Button size="sm" onClick={() => setApproving(account)}>
                        Review &amp; approve
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => setRejecting(account)}>
                        Reject
                      </Button>
                    </>
                  ) : account.change_requested_at && !account.change_released_at ? (
                    <Button size="sm" variant="secondary" onClick={() => setReleasing(account)}>
                      Release for new details
                    </Button>
                  ) : null
                }
              />
            );
          })}
        </div>
      ) : null}

      {data && data.count > 0 ? (
        <Pager
          className="mt-4"
          label="Bank accounts"
          page={list.page}
          pageSize={LIST_PAGE_SIZE}
          count={data.count}
          onPage={list.setPage}
          busy={accountsQuery.isFetching}
          noun={["account", "accounts"]}
        />
      ) : null}

      <Modal
        open={approving !== null}
        onClose={() => !busy && closeDialogs()}
        title="Approve bank account"
        footer={
          <>
            <Button variant="secondary" onClick={closeDialogs} disabled={busy}>
              Cancel
            </Button>
            <Button onClick={() => approving && approve.mutate(approving)} disabled={busy}>
              {approve.isPending ? "Approving…" : "Approve"}
            </Button>
          </>
        }
      >
        {approving ? (
          <div className="space-y-4 text-sm">
            <p className="text-ink/80">
              Check that the name on the bank account belongs to this school (or its
              proprietor) before approving.
            </p>
            <NameCheck account={approving} />
            <Card>
              <CardBody className="space-y-1 py-3">
                <p>
                  <span className="text-ink/65">Bank: </span>
                  {approving.bank_name}
                </p>
                <p>
                  <span className="text-ink/65">Account: </span>
                  <span style={{ fontFamily: "var(--font-mono)" }}>
                    {approving.account_number || "Not on record"}
                  </span>
                </p>
                <p>
                  <span className="text-ink/65">Submitted by: </span>
                  {approving.submitted_by ?? "—"}
                </p>
              </CardBody>
            </Card>
            {approving.replaces ? (
              <p className="text-ink/80">
                This replaces {approving.replaces.bank_name} {approving.replaces.account_number}{" "}
                ({approving.replaces.account_name}), which is taking payments now. Approving moves
                new online payments to this account straight away, and the school&apos;s admins and
                bursars are emailed.
              </p>
            ) : (
              <p className="text-ink/80">
                Approving turns on online fee payments for this school. Paystack settles
                parents&apos; payments to this account, and the school&apos;s admins and
                bursars are emailed.
              </p>
            )}
            {actionError ? <p className="font-medium text-danger-ink">{actionError}</p> : null}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={rejecting !== null}
        onClose={() => !busy && closeDialogs()}
        title="Reject bank account"
        footer={
          <>
            <Button variant="secondary" onClick={closeDialogs} disabled={busy}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() =>
                rejecting && reject.mutate({ account: rejecting, reason: reason.trim() })
              }
              disabled={busy || !reason.trim()}
            >
              {reject.isPending ? "Rejecting…" : "Reject"}
            </Button>
          </>
        }
      >
        {rejecting ? (
          <div className="space-y-4 text-sm">
            <NameCheck account={rejecting} />
            <div className="space-y-1.5">
              <Label htmlFor="reject-reason">Reason</Label>
              <Textarea
                id="reject-reason"
                rows={3}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="e.g. The account name does not match the school."
              />
              <p className="text-xs text-ink/65">
                The school&apos;s admins are emailed this reason. The details are removed so
                they can submit the correct account.
                {rejecting.replaces ? " Fees keep settling to the current account." : ""}
              </p>
            </div>
            {actionError ? <p className="font-medium text-danger-ink">{actionError}</p> : null}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={releasing !== null}
        onClose={() => !busy && closeDialogs()}
        title="Let this school change its account?"
        footer={
          <>
            <Button variant="secondary" onClick={closeDialogs} disabled={busy}>
              Cancel
            </Button>
            <Button
              onClick={() => releasing && release.mutate(releasing)}
              disabled={busy}
            >
              {release.isPending ? "Releasing…" : "Release"}
            </Button>
          </>
        }
      >
        {releasing ? (
          <div className="space-y-4 text-sm">
            <p className="text-ink/80">
              <strong>{releasing.school_name}</strong> asked to change this account:
              {" "}“{releasing.change_request_note}”
            </p>
            <p className="text-ink/80">
              Confirm the request with the school by phone first. Releasing lets the school add
              its new account. Fees keep settling to {releasing.bank_name}{" "}
              {releasing.account_number || ""} until you approve the new one. The school&apos;s
              admins are emailed.
            </p>
            {actionError ? <p className="font-medium text-danger-ink">{actionError}</p> : null}
          </div>
        ) : null}
      </Modal>

      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
