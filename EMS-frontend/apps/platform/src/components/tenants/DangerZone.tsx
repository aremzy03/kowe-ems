"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button, Card, CardBody, Input, Label } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import {
  cancelTenantDeletion,
  changeTenantAddress,
  deleteTenant,
  scheduleTenantDeletion,
  type PlatformTenantDetail,
  type StepUp,
} from "@/lib/api/platform";

type Props = {
  tenant: PlatformTenantDetail;
  onAddressChanged: (next: PlatformTenantDetail) => void;
  onDeletionDateChanged: (next: PlatformTenantDetail) => void;
  onDeleted: (schoolName: string) => void;
};

type FieldErrors = Record<string, string>;

function readErrors(err: unknown): { fields: FieldErrors; form: string | null } {
  if (err instanceof ApiRequestError) {
    const mapped = mapDrfErrors(err.data);
    return { fields: mapped.fields, form: mapped.form ?? null };
  }
  return { fields: {}, form: err instanceof Error ? err.message : "Request failed" };
}

/** YYYY-MM-DD, `days` from today, in the operator's own time zone. */
function dayFromNow(days: number) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, "0")).join("-");
}

function longDate(iso: string) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
}

const EMPTY_STEP_UP: StepUp = { confirm_slug: "", password: "", totp_code: "" };

/**
 * The verification both dangerous actions share: type the school's current
 * address, then re-enter the operator's password (and authenticator code).
 * The API enforces all of it; the form only mirrors the rules.
 */
function StepUpFields({
  idPrefix,
  slug,
  value,
  errors,
  onChange,
}: {
  idPrefix: string;
  slug: string;
  value: StepUp;
  errors: FieldErrors;
  onChange: (next: StepUp) => void;
}) {
  return (
    <div className="space-y-3 rounded-[var(--radius-nb-sm)] border border-ink/30 bg-paper p-3">
      <div className="space-y-1.5">
        <Label htmlFor={`${idPrefix}-confirm`}>
          Type <span style={{ fontFamily: "var(--font-mono)" }}>{slug}</span> to confirm
        </Label>
        <Input
          id={`${idPrefix}-confirm`}
          value={value.confirm_slug}
          onChange={(e) => onChange({ ...value, confirm_slug: e.target.value })}
          autoComplete="off"
          spellCheck={false}
          style={{ fontFamily: "var(--font-mono)" }}
        />
        {errors.confirm_slug ? <p className="text-danger-ink">{errors.confirm_slug}</p> : null}
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={`${idPrefix}-password`}>Your password</Label>
        <Input
          id={`${idPrefix}-password`}
          type="password"
          autoComplete="current-password"
          value={value.password}
          onChange={(e) => onChange({ ...value, password: e.target.value })}
        />
        {errors.password ? <p className="text-danger-ink">{errors.password}</p> : null}
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={`${idPrefix}-totp`}>Authenticator code</Label>
        <Input
          id={`${idPrefix}-totp`}
          inputMode="numeric"
          autoComplete="one-time-code"
          placeholder="If you use two-factor sign-in"
          value={value.totp_code ?? ""}
          onChange={(e) => onChange({ ...value, totp_code: e.target.value })}
          style={{ fontFamily: "var(--font-mono)" }}
        />
        {errors.totp_code ? <p className="text-danger-ink">{errors.totp_code}</p> : null}
      </div>
    </div>
  );
}

export function DangerZone({ tenant, onAddressChanged, onDeletionDateChanged, onDeleted }: Props) {
  const slug = tenant.slug;
  const rootDomain = (tenant.primary_domain ?? "").split(".").slice(1).join(".") || "localhost";

  const [addressOpen, setAddressOpen] = useState(false);
  const [newSlug, setNewSlug] = useState("");
  const [keepOld, setKeepOld] = useState(true);
  const [addressStepUp, setAddressStepUp] = useState<StepUp>(EMPTY_STEP_UP);
  const [addressErrors, setAddressErrors] = useState<FieldErrors>({});
  const [addressFormError, setAddressFormError] = useState<string | null>(null);

  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteStepUp, setDeleteStepUp] = useState<StepUp>(EMPTY_STEP_UP);
  const [deleteErrors, setDeleteErrors] = useState<FieldErrors>({});
  const [deleteFormError, setDeleteFormError] = useState<string | null>(null);

  const [leaveOpen, setLeaveOpen] = useState(false);
  const [dueOn, setDueOn] = useState("");
  const [leaveStepUp, setLeaveStepUp] = useState<StepUp>(EMPTY_STEP_UP);
  const [leaveErrors, setLeaveErrors] = useState<FieldErrors>({});
  const [leaveFormError, setLeaveFormError] = useState<string | null>(null);

  const schedule = useMutation({
    mutationFn: () => scheduleTenantDeletion(tenant.id, { ...leaveStepUp, due_on: dueOn }),
    onSuccess: (next) => {
      closeLeave();
      onDeletionDateChanged(next);
    },
    onError: (err) => {
      const { fields, form } = readErrors(err);
      setLeaveErrors(fields);
      setLeaveFormError(form);
      setLeaveStepUp((v) => ({ ...v, password: "", totp_code: "" }));
    },
  });

  const cancelLeave = useMutation({
    mutationFn: () => cancelTenantDeletion(tenant.id),
    onSuccess: onDeletionDateChanged,
  });

  const change = useMutation({
    mutationFn: () =>
      changeTenantAddress(tenant.id, {
        ...addressStepUp,
        new_slug: newSlug.trim().toLowerCase(),
        keep_old_address: keepOld,
      }),
    onSuccess: (next) => {
      closeAddress();
      onAddressChanged(next);
    },
    onError: (err) => {
      const { fields, form } = readErrors(err);
      // The API reports format problems under "slug" and clashes under "new_slug".
      if (fields.slug && !fields.new_slug) fields.new_slug = fields.slug;
      setAddressErrors(fields);
      setAddressFormError(form);
      setAddressStepUp((v) => ({ ...v, password: "", totp_code: "" }));
    },
  });

  const remove = useMutation({
    mutationFn: () => deleteTenant(tenant.id, deleteStepUp),
    onSuccess: (result) => onDeleted(result.school_name),
    onError: (err) => {
      const { fields, form } = readErrors(err);
      setDeleteErrors(fields);
      setDeleteFormError(form);
      setDeleteStepUp((v) => ({ ...v, password: "", totp_code: "" }));
    },
  });

  function closeAddress() {
    setAddressOpen(false);
    setNewSlug("");
    setKeepOld(true);
    setAddressStepUp(EMPTY_STEP_UP);
    setAddressErrors({});
    setAddressFormError(null);
  }

  function closeLeave() {
    setLeaveOpen(false);
    setLeaveStepUp(EMPTY_STEP_UP);
    setLeaveErrors({});
    setLeaveFormError(null);
  }

  function closeDelete() {
    if (remove.isPending) return;
    setDeleteOpen(false);
    setDeleteStepUp(EMPTY_STEP_UP);
    setDeleteErrors({});
    setDeleteFormError(null);
  }

  const typedMatches = (typed: string) => typed.trim().toLowerCase() === slug.toLowerCase();
  const canChange =
    newSlug.trim() && typedMatches(addressStepUp.confirm_slug) && addressStepUp.password;
  const canSchedule = dueOn && typedMatches(leaveStepUp.confirm_slug) && leaveStepUp.password;
  const canDelete = typedMatches(deleteStepUp.confirm_slug) && deleteStepUp.password;
  const members = Object.values(tenant.members ?? {}).reduce((sum, n) => sum + (n ?? 0), 0);

  return (
    <>
      <Card className="mt-4 border-danger">
        <CardBody className="space-y-4">
          <h2 className="text-lg font-bold text-danger-ink" style={{ fontFamily: "var(--font-heading)" }}>
            Danger zone
          </h2>

          <div className="flex flex-col gap-3 border-b border-rule pb-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="font-semibold">Change web address</p>
              <p className="text-sm text-ink/70">
                Moves the school to a new address. Signed-in users stay signed in; the old
                address can keep working.
              </p>
            </div>
            <Button variant="secondary" size="sm" className="shrink-0" onClick={() => setAddressOpen(true)}>
              Change address
            </Button>
          </div>

          <div className="flex flex-col gap-3 border-b border-rule pb-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="font-semibold">School is leaving</p>
              <p className="text-sm text-ink/70">
                {tenant.deletion_due_on
                  ? `The school and all its data will be deleted on ${longDate(tenant.deletion_due_on)}.`
                  : "Set a date to delete the school. It keeps working until then, so its admins can download their records."}
              </p>
              {cancelLeave.isError ? (
                <p role="alert" className="text-sm text-danger-ink">
                  {readErrors(cancelLeave.error).form ?? "Could not cancel the deletion"}
                </p>
              ) : null}
            </div>
            {tenant.deletion_due_on ? (
              <Button
                variant="secondary"
                size="sm"
                className="shrink-0"
                disabled={cancelLeave.isPending}
                onClick={() => cancelLeave.mutate()}
              >
                {cancelLeave.isPending ? "Cancelling…" : "Cancel deletion"}
              </Button>
            ) : (
              <Button
                variant="secondary"
                size="sm"
                className="shrink-0"
                onClick={() => {
                  setDueOn(dayFromNow(30));
                  setLeaveOpen(true);
                }}
              >
                Schedule deletion
              </Button>
            )}
          </div>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="font-semibold">Delete school now</p>
              <p className="text-sm text-ink/70">
                {tenant.can_delete
                  ? "Permanently deletes the school and all its data. This cannot be undone."
                  : `Not available: ${tenant.delete_blocked_reason ?? "see the school status."}`}
              </p>
            </div>
            <Button
              variant="destructive"
              size="sm"
              className="shrink-0"
              disabled={!tenant.can_delete}
              onClick={() => setDeleteOpen(true)}
            >
              Delete school
            </Button>
          </div>
        </CardBody>
      </Card>

      <Modal
        open={addressOpen}
        onClose={() => !change.isPending && closeAddress()}
        title="Change web address"
        footer={
          <>
            <Button variant="secondary" onClick={closeAddress} disabled={change.isPending}>
              Cancel
            </Button>
            <Button onClick={() => change.mutate()} disabled={!canChange || change.isPending}>
              {change.isPending ? "Changing…" : "Change address"}
            </Button>
          </>
        }
      >
        <form
          className="space-y-4 text-sm"
          onSubmit={(e) => {
            e.preventDefault();
            if (canChange) change.mutate();
          }}
        >
          <p>
            Current address:{" "}
            <span className="font-semibold" style={{ fontFamily: "var(--font-mono)" }}>
              {tenant.primary_domain}
            </span>
          </p>
          <div className="space-y-1.5">
            <Label htmlFor="addr-new">New address</Label>
            <div className="flex items-stretch overflow-hidden rounded-[var(--radius-nb-sm)] border border-ink bg-paper-field focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-[3px] focus-within:outline-accent-1-ink">
              <input
                id="addr-new"
                value={newSlug}
                onChange={(e) => setNewSlug(e.target.value.toLowerCase())}
                className="min-w-0 flex-1 bg-transparent px-3 py-2 text-ink outline-none"
                style={{ fontFamily: "var(--font-mono)" }}
                autoComplete="off"
                spellCheck={false}
              />
              <span
                className="flex shrink-0 items-center border-l border-ink/30 bg-paper-tint px-3 text-ink/70"
                style={{ fontFamily: "var(--font-mono)" }}
              >
                .{rootDomain}
              </span>
            </div>
            {addressErrors.new_slug ? <p className="text-danger-ink">{addressErrors.new_slug}</p> : null}
          </div>
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={keepOld}
              onChange={(e) => setKeepOld(e.target.checked)}
            />
            <span>
              Keep <span style={{ fontFamily: "var(--font-mono)" }}>{tenant.primary_domain}</span>{" "}
              working as well, so links in earlier emails and bookmarks still open the school.
            </span>
          </label>
          {!keepOld ? (
            <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-3 py-2">
              The old address will stop working immediately. Pending invite links that use it
              will break.
            </p>
          ) : null}
          <p className="text-ink/70">
            The school&apos;s admins are emailed the new address.
          </p>
          <StepUpFields
            idPrefix="addr"
            slug={slug}
            value={addressStepUp}
            errors={addressErrors}
            onChange={setAddressStepUp}
          />
          {addressFormError ? <p className="font-medium text-danger-ink">{addressFormError}</p> : null}
        </form>
      </Modal>

      <Modal
        open={leaveOpen}
        onClose={() => !schedule.isPending && closeLeave()}
        title="Schedule deletion"
        footer={
          <>
            <Button variant="secondary" onClick={closeLeave} disabled={schedule.isPending}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => schedule.mutate()}
              disabled={!canSchedule || schedule.isPending}
            >
              {schedule.isPending ? "Scheduling…" : "Schedule deletion"}
            </Button>
          </>
        }
      >
        <form
          className="space-y-4 text-sm"
          onSubmit={(e) => {
            e.preventDefault();
            if (canSchedule) schedule.mutate();
          }}
        >
          <p>
            On this date, <span className="font-semibold">{tenant.school_name}</span> and everything stored for it are
            deleted for good, including its invoices and payment records. You can cancel until then.
          </p>
          <div className="space-y-1.5">
            <Label htmlFor="leave-date">Delete on</Label>
            <Input
              id="leave-date"
              type="date"
              min={dayFromNow(1)}
              max={dayFromNow(90)}
              value={dueOn}
              onChange={(e) => setDueOn(e.target.value)}
            />
            <p className="text-ink/70">At most 90 days from today.</p>
            {leaveErrors.due_on ? <p className="text-danger-ink">{leaveErrors.due_on}</p> : null}
          </div>
          <p className="text-ink/70">
            The school&apos;s admins are emailed now and again a week before, asking them to download their records.
          </p>
          <StepUpFields
            idPrefix="leave"
            slug={slug}
            value={leaveStepUp}
            errors={leaveErrors}
            onChange={setLeaveStepUp}
          />
          {leaveFormError ? <p className="font-medium text-danger-ink">{leaveFormError}</p> : null}
        </form>
      </Modal>

      <Modal
        open={deleteOpen}
        onClose={closeDelete}
        title="Delete school"
        footer={
          <>
            <Button variant="secondary" onClick={closeDelete} disabled={remove.isPending}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              onClick={() => remove.mutate()}
              disabled={!canDelete || remove.isPending}
            >
              {remove.isPending ? "Deleting…" : "Delete permanently"}
            </Button>
          </>
        }
      >
        <form
          className="space-y-4 text-sm"
          onSubmit={(e) => {
            e.preventDefault();
            if (canDelete) remove.mutate();
          }}
        >
          <div className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-danger bg-wash-danger px-3 py-2">
            <p className="font-semibold">This cannot be undone.</p>
            <p className="mt-1">
              Everything stored for <span className="font-semibold">{tenant.school_name}</span> is
              deleted: {tenant.student_count} student record{tenant.student_count === 1 ? "" : "s"},{" "}
              {members} membership{members === 1 ? "" : "s"}, results, attendance, invoices,
              stored files and its bank-account record. The address {tenant.primary_domain} is freed for reuse.
            </p>
          </div>
          <p className="text-ink/70">
            Kowe keeps its own list of the school&apos;s online payments (reference, amount and date). Accounts that
            belong to no other school are erased after six months.
          </p>
          <StepUpFields
            idPrefix="del"
            slug={slug}
            value={deleteStepUp}
            errors={deleteErrors}
            onChange={setDeleteStepUp}
          />
          {deleteFormError ? <p className="font-medium text-danger-ink">{deleteFormError}</p> : null}
        </form>
      </Modal>
    </>
  );
}
