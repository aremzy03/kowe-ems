"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  Input,
  Label,
  Money,
  PageHeader,
  Select,
} from "@/components/ui";
import { Modal, Toast } from "@/components/ui/client";
import { DangerZone } from "@/components/tenants/DangerZone";
import { NG_STATES } from "@/lib/ng-states";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import {
  fetchTenant,
  inviteTenantAdmin,
  updateTenant,
  type PlatformTenantDetail,
} from "@/lib/api/platform";

function formatWhen(value: string | null | undefined) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(
    date,
  );
}

function errorText(err: unknown, fallback: string) {
  if (err instanceof ApiRequestError) {
    const mapped = mapDrfErrors(err.data);
    return mapped.form ?? Object.values(mapped.fields)[0] ?? err.message;
  }
  return err instanceof Error ? err.message : fallback;
}

function historyDetail(entry: PlatformTenantDetail["history"][number]): string {
  const d = entry.details ?? {};
  switch (entry.action) {
    case "renamed":
      return `${d.from ?? "?"} → ${d.to ?? "?"}`;
    case "address_changed":
      return `${d.from_address ?? "?"} → ${d.to_address ?? "?"}${
        d.old_address_kept === "True" ? " (old address kept)" : ""
      }`;
    case "admin_invited":
      return d.email ?? "";
    case "deletion_scheduled":
      return d.due_on ? `for ${d.due_on}` : "";
    case "provisioned":
      return d.address ? `${d.address}, first admin ${d.admin_email ?? "?"}` : "";
    default:
      return "";
  }
}

function Section({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardBody className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
            {title}
          </h2>
          {action}
        </div>
        {children}
      </CardBody>
    </Card>
  );
}

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 bg-paper p-3">
      <p className="text-xs font-medium text-ink/65">{label}</p>
      <p className="mt-1 text-xl font-bold" style={{ fontFamily: "var(--font-mono)" }}>
        {value}
      </p>
    </div>
  );
}

function Row({ label, children, mono }: { label: string; children: ReactNode; mono?: boolean }) {
  return (
    <div className="grid grid-cols-[6.5rem_1fr] gap-3 py-1.5 text-sm sm:grid-cols-[10rem_1fr]">
      <dt className="text-ink/65">{label}</dt>
      <dd className="min-w-0 break-words" style={mono ? { fontFamily: "var(--font-mono)" } : undefined}>
        {children}
      </dd>
    </div>
  );
}

function TenantDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const params = useSearchParams();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState("");
  const [stateName, setStateName] = useState("");
  const [confirmStatus, setConfirmStatus] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [dialogError, setDialogError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(() =>
    params.get("created") === "1"
      ? params.get("invite") === "failed"
        ? "School created, but the admin invite email failed. Send it again below."
        : "School created. The admin invite is on its way."
      : null,
  );

  const queryKey = ["platform", "tenant", id];
  const { data: tenant, isLoading, error } = useQuery({
    queryKey,
    queryFn: () => fetchTenant(id),
    enabled: Boolean(id),
  });

  function afterChange(next: PlatformTenantDetail) {
    queryClient.setQueryData(queryKey, next);
    void queryClient.invalidateQueries({ queryKey: ["platform", "tenants"] });
  }

  const rename = useMutation({
    mutationFn: (changes: { school_name?: string; state?: string }) => updateTenant(id, changes),
    onSuccess: (next) => {
      afterChange(next);
      setEditing(false);
      setDialogError(null);
      setToast("School updated.");
    },
    onError: (err) => setDialogError(errorText(err, "Could not save")),
  });

  const toggleActive = useMutation({
    mutationFn: (is_active: boolean) => updateTenant(id, { is_active }),
    onSuccess: (next) => {
      afterChange(next);
      setConfirmStatus(false);
      setDialogError(null);
      setToast(next.is_active ? "School reactivated." : "School deactivated.");
    },
    onError: (err) => setDialogError(errorText(err, "Could not change status")),
  });

  const invite = useMutation({
    mutationFn: (email: string) => inviteTenantAdmin(id, email),
    onSuccess: (result) => {
      setInviteEmail("");
      setInviteError(null);
      void queryClient.invalidateQueries({ queryKey });
      setToast(
        result.invite_sent
          ? `Invite sent to ${result.email}.`
          : `Invite saved for ${result.email}, but the email failed. Try again.`,
      );
    },
    onError: (err) => setInviteError(errorText(err, "Could not send the invite")),
  });

  if (isLoading) return <p className="text-sm text-ink/70">Loading school…</p>;
  if (error || !tenant) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-danger-ink">{errorText(error, "School not found.")}</p>
        <Link href="/tenants" className="text-sm font-semibold underline">
          Back to tenants
        </Link>
      </div>
    );
  }

  const members = tenant.members ?? {};
  const account = tenant.payment_account;
  const activeAdmins = tenant.admins.filter((a) => a.is_active);
  const busy = rename.isPending || toggleActive.isPending;

  return (
    <div>
      <Link href="/tenants" className="mb-3 inline-block text-sm font-medium text-ink/70 underline">
        ← Tenants
      </Link>
      <PageHeader
        title={tenant.school_name}
        description={[tenant.primary_domain, tenant.state].filter(Boolean).join(" · ") || undefined}
        actions={
          <>
            <Badge variant={tenant.is_active ? "success" : "warning"}>
              {tenant.is_active ? "Active" : "Inactive"}
            </Badge>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                setName(tenant.school_name);
                setStateName(tenant.state ?? "");
                setDialogError(null);
                setEditing(true);
              }}
            >
              Edit school
            </Button>
            <Button
              size="sm"
              variant={tenant.is_active ? "destructive" : "primary"}
              onClick={() => {
                setDialogError(null);
                setConfirmStatus(true);
              }}
            >
              {tenant.is_active ? "Deactivate" : "Reactivate"}
            </Button>
          </>
        }
      />

      {!tenant.is_active ? (
        <p className="mb-6 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-3 py-2 text-sm">
          This school is inactive. Nobody can sign in, and Paystack payments for it are not
          applied.
        </p>
      ) : null}
      {activeAdmins.length === 0 ? (
        <p className="mb-6 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-info px-3 py-2 text-sm">
          {tenant.pending_admin_invites.length
            ? "No admin has accepted an invite yet."
            : "This school has no active admin. Invite one below."}
        </p>
      ) : null}

      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Stat label="Students" value={tenant.student_count} />
        <Stat label="Admins" value={members.admin ?? 0} />
        <Stat label="Teachers" value={members.teacher ?? 0} />
        <Stat label="Bursars" value={members.bursar ?? 0} />
        <Stat label="Parents" value={members.parent ?? 0} />
        <Stat label="Payments" value={tenant.revenue.transaction_count} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title="Details">
          <dl className="divide-y divide-rule">
            <Row label="Web address" mono>
              {tenant.primary_domain ?? "—"}
            </Row>
            {tenant.domains.some((d) => !d.is_primary) ? (
              <Row label="Also answers at" mono>
                {tenant.domains
                  .filter((d) => !d.is_primary)
                  .map((d) => d.domain)
                  .join(", ")}
              </Row>
            ) : null}
            <Row label="Slug" mono>
              {tenant.slug}
            </Row>
            <Row label="Schema" mono>
              {tenant.schema_name}
            </Row>
            <Row label="Created">{formatWhen(tenant.created_at)}</Row>
            <Row label="Last webhook">{formatWhen(tenant.last_webhook_at)}</Row>
          </dl>
        </Section>

        <Section
          title="Bank account"
          action={
            account?.approval_status === "pending_approval" ? (
              <Link href="/bank-accounts" className="text-sm font-semibold underline">
                Review
              </Link>
            ) : null
          }
        >
          {account ? (
            <dl className="divide-y divide-rule">
              <Row label="Status">
                {account.approval_status === "approved" ? (
                  <Badge variant="success">Approved</Badge>
                ) : (
                  <Badge variant="warning">Pending</Badge>
                )}
              </Row>
              <Row label="Name on account">{account.account_name}</Row>
              <Row label="Bank">{account.bank_name}</Row>
              <Row label="Account" mono={Boolean(account.account_number)}>
                {account.account_number || "Not on record"}
              </Row>
              {account.approved_at ? (
                <Row label="Approved">{formatWhen(account.approved_at)}</Row>
              ) : null}
            </dl>
          ) : (
            <p className="text-sm text-ink/70">
              Not set up. Parents pay at the bursar until a school admin submits bank details
              and you approve them.
            </p>
          )}
        </Section>

        <Section title="Revenue (all time)">
          <dl className="divide-y divide-rule">
            <Row label="Gross volume">
              <Money amount={Number(tenant.revenue.gross_amount)} />
            </Row>
            <Row label="Commission">
              <Money amount={Number(tenant.revenue.commission_amount)} />
            </Row>
            <Row label="Online payments" mono>
              {tenant.revenue.transaction_count}
            </Row>
          </dl>
        </Section>

        <Section title="School admins">
          {tenant.admins.length ? (
            <ul className="divide-y divide-rule text-sm">
              {tenant.admins.map((admin) => (
                <li key={admin.email} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <div className="min-w-0">
                    <p className="break-words font-medium">{admin.name || admin.email}</p>
                    {admin.name && admin.name !== admin.email ? (
                      <p className="break-words text-xs text-ink/65">{admin.email}</p>
                    ) : null}
                  </div>
                  {!admin.is_active ? <Badge variant="warning">Deactivated</Badge> : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-ink/70">No admin has joined yet.</p>
          )}

          {tenant.pending_admin_invites.length ? (
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wide text-ink/60">
                Invited, not yet accepted
              </p>
              <ul className="text-sm">
                {tenant.pending_admin_invites.map((inv) => (
                  <li key={inv.email} className="flex flex-wrap justify-between gap-2 py-1">
                    <span className="break-words">{inv.email}</span>
                    <span className="text-xs text-ink/65">expires {formatWhen(inv.expires_at)}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <form
            className="space-y-1.5 border-t border-rule pt-3"
            onSubmit={(e) => {
              e.preventDefault();
              setInviteError(null);
              invite.mutate(inviteEmail.trim());
            }}
          >
            <Label htmlFor="invite-email">Invite an admin</Label>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input
                id="invite-email"
                type="email"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="admin@school.edu.ng"
                className="sm:flex-1"
              />
              <Button type="submit" size="sm" disabled={!inviteEmail.trim() || invite.isPending}>
                {invite.isPending ? "Sending…" : "Send invite"}
              </Button>
            </div>
            <p className="text-xs text-ink/65">
              Resending to the same email replaces the earlier invite.
            </p>
            {inviteError ? <p className="text-sm text-danger-ink">{inviteError}</p> : null}
          </form>
        </Section>

        <Section title="History">
          {tenant.history.length ? (
            <ul className="divide-y divide-rule text-sm">
              {tenant.history.map((entry, i) => (
                <li key={`${entry.created_at}-${i}`} className="py-2">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                    <span className="font-medium">{entry.label}</span>
                    <span className="text-xs text-ink/65">{formatWhen(entry.created_at)}</span>
                  </div>
                  <p className="break-words text-xs text-ink/65">
                    {historyDetail(entry)}
                    {entry.actor_email ? ` · by ${entry.actor_email}` : ""}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-ink/70">No operator actions recorded yet.</p>
          )}
        </Section>
      </div>

      <DangerZone
        tenant={tenant}
        onAddressChanged={(next) => {
          afterChange(next);
          setToast(`Address changed to ${next.primary_domain}. The school's admins were emailed.`);
        }}
        onDeletionDateChanged={(next) => {
          afterChange(next);
          setToast(
            next.deletion_due_on
              ? "Deletion scheduled. The school's admins were emailed."
              : "Deletion cancelled. The school's admins were emailed.",
          );
        }}
        onDeleted={(schoolName) => {
          void queryClient.invalidateQueries({ queryKey: ["platform", "tenants"] });
          queryClient.removeQueries({ queryKey });
          router.push(`/tenants?deleted=${encodeURIComponent(schoolName)}`);
        }}
      />

      <Modal
        open={editing}
        onClose={() => !busy && setEditing(false)}
        title="Edit school"
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditing(false)} disabled={busy}>
              Cancel
            </Button>
            <Button
              type="submit"
              form="edit-tenant"
              disabled={
                busy ||
                !name.trim() ||
                (name.trim() === tenant.school_name && stateName === (tenant.state ?? ""))
              }
            >
              {rename.isPending ? "Saving…" : "Save"}
            </Button>
          </>
        }
      >
        <form
          id="edit-tenant"
          className="space-y-3 text-sm"
          onSubmit={(e) => {
            e.preventDefault();
            const changes: { school_name?: string; state?: string } = {};
            if (name.trim() !== tenant.school_name) changes.school_name = name.trim();
            if (stateName !== (tenant.state ?? "")) changes.state = stateName;
            rename.mutate(changes);
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="edit-name">School name</Label>
            <Input id="edit-name" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <p className="text-xs text-ink/65">
            Shown on report cards, invites and emails. The web address ({tenant.primary_domain})
            stays the same.
          </p>
          <div className="space-y-1.5">
            <Label htmlFor="edit-state">State</Label>
            <Select id="edit-state" value={stateName} onChange={(e) => setStateName(e.target.value)}>
              <option value="">Not set</option>
              {NG_STATES.map((s) => (
                <option key={s} value={s}>
                  {s === "FCT" ? "FCT (Abuja)" : s}
                </option>
              ))}
            </Select>
            <p className="text-xs text-ink/65">Shown next to the name in kowe.app&apos;s school search.</p>
          </div>
          {dialogError ? <p className="font-medium text-danger-ink">{dialogError}</p> : null}
        </form>
      </Modal>

      <Modal
        open={confirmStatus}
        onClose={() => !busy && setConfirmStatus(false)}
        title={tenant.is_active ? "Deactivate school" : "Reactivate school"}
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmStatus(false)} disabled={busy}>
              Cancel
            </Button>
            <Button
              variant={tenant.is_active ? "destructive" : "primary"}
              onClick={() => toggleActive.mutate(!tenant.is_active)}
              disabled={busy}
            >
              {toggleActive.isPending
                ? "Saving…"
                : tenant.is_active
                  ? "Deactivate"
                  : "Reactivate"}
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-sm">
          {tenant.is_active ? (
            <>
              <p>
                <span className="font-semibold">{tenant.school_name}</span> will be locked:
                admins, teachers, bursars and parents can&apos;t sign in, and Paystack payments
                for it are logged but not applied.
              </p>
              <p className="text-ink/70">No data is deleted. You can reactivate it at any time.</p>
            </>
          ) : (
            <p>
              Everyone at <span className="font-semibold">{tenant.school_name}</span> can sign in
              again, and new Paystack payments are applied.
            </p>
          )}
          {dialogError ? <p className="font-medium text-danger-ink">{dialogError}</p> : null}
        </div>
      </Modal>

      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} durationMs={5000} />
    </div>
  );
}

export default function TenantDetailPage() {
  return (
    <Suspense fallback={<p className="text-sm text-ink/70">Loading school…</p>}>
      <TenantDetail />
    </Suspense>
  );
}
