"use client";

import Link from "next/link";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  Input,
  Label,
  PageHeader,
  Textarea,
} from "@/components/ui";
import { EntitySearchField, Modal, Toast } from "@/components/ui/client";
import { twoFactorStatus } from "@/lib/api/auth";
import { financeApi } from "@/lib/api/finance";
import { ApiRequestError } from "@/lib/api/client";
import { formatApiError, mapDrfErrors } from "@/lib/api/errors";
import { formatDay } from "@/lib/format-date";
import { useAppSession } from "@/lib/auth/use-app-session";
import { BANK_ALIASES } from "@/lib/finance/bank-aliases";

type SettlementAccount = {
  bank_code?: string;
  bank_name?: string;
  account_number?: string;
  account_name?: string;
  subaccount_code?: string;
  is_verified?: boolean;
  is_active?: boolean;
  approval_status?: "pending_approval" | "approved";
  change_requested_at?: string | null;
  change_request_note?: string;
  change_requested_by_name?: string | null;
  change_released_at?: string | null;
};

type PaymentAccountResponse = {
  onboarded?: boolean;
  detail?: string;
  /** The account taking payments, or a first one awaiting approval. */
  account?: SettlementAccount;
  /** New details awaiting approval; `account` stays live until then. */
  replacement?: SettlementAccount | null;
};

/** Nigerian (NUBAN) account numbers are 10 digits. */
const ACCOUNT_DIGITS = 10;
const CODE_DIGITS = 6;

const digitsOnly = (value: string, max: number) => value.replace(/\D/g, "").slice(0, max);

function lookupError(err: unknown): string {
  if (err instanceof ApiRequestError) {
    if (err.status === 429) return "Too many checks in a short time. Try again in a few minutes.";
    const mapped = mapDrfErrors(err.data);
    return (
      mapped.fields.account_number ??
      mapped.fields.bank_code ??
      mapped.form ??
      formatApiError(err, "Could not check the account")
    );
  }
  return formatApiError(err, "Could not check the account");
}

export function PaymentAccountPanel() {
  const queryClient = useQueryClient();
  const { role } = useAppSession();
  const canSubmit = role === "admin";
  const [bankCode, setBankCode] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [totpCode, setTotpCode] = useState("");
  // The admin confirms the bank-held name is the school's before saving.
  const [confirmedName, setConfirmedName] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");

  const query = useQuery({
    queryKey: ["finance", "payment-account"],
    queryFn: () => financeApi.paymentAccount.get() as Promise<PaymentAccountResponse>,
  });

  const account = query.data?.onboarded ? query.data.account : undefined;
  const configured = Boolean(account?.subaccount_code || account?.is_verified);
  const replacement = query.data?.replacement ?? undefined;
  // Released by the platform team: new details may be added while this
  // account keeps taking payments.
  const replacing = configured && Boolean(account?.change_released_at) && !replacement;
  const showForm = canSubmit && query.isSuccess && (!configured || replacing);
  // Start the form's own requests alongside the account request instead of
  // after it, unless we already know the school has an account.
  const mayNeedForm = canSubmit && !(query.isSuccess && configured && !replacing);

  const banks = useQuery({
    queryKey: ["finance", "banks"],
    queryFn: financeApi.paymentAccount.banks,
    enabled: mayNeedForm,
    staleTime: 60 * 60 * 1000,
  });
  const bankOptions = useMemo(
    () =>
      (banks.data ?? []).map((bank) => ({
        id: bank.code,
        label: bank.name,
        keywords: BANK_ALIASES[bank.code] ?? "",
      })),
    [banks.data],
  );
  const bankName = banks.data?.find((bank) => bank.code === bankCode)?.name;

  // Saving needs a code from the admin's authenticator. Without one the save
  // can only fail, so say so before they fill anything in.
  const twoFactor = useQuery({
    queryKey: ["auth", "2fa-status"],
    queryFn: twoFactorStatus,
    enabled: mayNeedForm,
  });
  const needsAuthenticator = twoFactor.isSuccess && !twoFactor.data.enrolled;

  const numberComplete = accountNumber.length === ACCOUNT_DIGITS;
  // Looks the name up as soon as there is a bank and a full number; the
  // same pair is never asked twice (the API is throttled per admin).
  const lookup = useQuery({
    queryKey: ["finance", "account-lookup", bankCode, accountNumber],
    queryFn: () =>
      financeApi.paymentAccount.lookup({ bank_code: bankCode, account_number: accountNumber }),
    enabled: showForm && Boolean(bankCode) && numberComplete,
    retry: false,
    staleTime: Infinity,
    gcTime: 10 * 60 * 1000,
  });
  const resolvedName = lookup.isSuccess ? lookup.data.account_name : null;
  const confirmed = Boolean(resolvedName && confirmedName === resolvedName);

  const save = useMutation({
    mutationFn: () =>
      financeApi.paymentAccount.save({
        bank_code: bankCode,
        account_number: accountNumber,
        // The server checks this matches what the bank says at save time.
        account_name: resolvedName ?? "",
        totp_code: totpCode,
      }),
    onSuccess: () => {
      setToast("Bank details submitted for approval.");
      setError(null);
      setBankCode("");
      setAccountNumber("");
      setTotpCode("");
      setConfirmedName(null);
      void queryClient.invalidateQueries({
        queryKey: ["finance", "payment-account"],
      });
    },
    onError: (err) => {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        setError(
          mapped.form ??
            mapped.fields.totp_code ??
            mapped.fields.account_name ??
            mapped.fields.account_number ??
            formatApiError(err, "Could not save the payment account"),
        );
      } else {
        setError(formatApiError(err, "Could not save the payment account"));
      }
    },
  });

  const refresh = () =>
    queryClient.invalidateQueries({ queryKey: ["finance", "payment-account"] });
  const requestChange = useMutation({
    mutationFn: () => financeApi.paymentAccount.requestChange(reason.trim()),
    onSuccess: () => {
      setAsking(false);
      setReason("");
      setToast("Change requested. The platform team will be in touch.");
      void refresh();
    },
  });
  const withdrawChange = useMutation({
    mutationFn: () => financeApi.paymentAccount.withdrawChange(),
    onSuccess: () => {
      setToast("Change withdrawn. Your current account stays in use.");
      setBankCode("");
      setAccountNumber("");
      setTotpCode("");
      setConfirmedName(null);
      setError(null);
      void refresh();
    },
  });

  const pending = configured && account?.approval_status === "pending_approval";
  const changeRequested = Boolean(account?.change_requested_at);

  // The one thing still standing between the admin and Save, in form order.
  const nextStep = !bankCode
    ? "Choose the bank."
    : !numberComplete
      ? "Enter the 10-digit account number."
      : lookup.isFetching
        ? "Checking the account…"
        : lookup.isError
          ? "Fix the bank or account number."
          : !confirmed
            ? "Confirm the name on the account."
            : totpCode.length < CODE_DIGITS
              ? "Enter the 6-digit code from your authenticator app."
              : null;
  const canSave = nextStep === null && !save.isPending;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (canSave) save.mutate();
  }

  // Any edit makes the last save error stale.
  function edited() {
    if (error) setError(null);
  }

  const remaining = ACCOUNT_DIGITS - accountNumber.length;
  const numberStatus: ReactNode =
    accountNumber && !numberComplete ? (
      <p className="text-ink/70">
        {remaining} more {remaining === 1 ? "digit" : "digits"}.
      </p>
    ) : numberComplete && !bankCode ? (
      <p className="text-ink/70">Choose the bank to check this number.</p>
    ) : numberComplete && lookup.isFetching ? (
      <p className="text-ink/70">Checking the account with {bankName ?? "the bank"}…</p>
    ) : numberComplete && lookup.isError ? (
      <p role="alert" className="text-danger-ink">{lookupError(lookup.error)}</p>
    ) : null;

  return (
    // Header and card share one column so the status badge sits over the card.
    <div className="max-w-2xl space-y-6">
      <PageHeader
        className="mb-0"
        title="Payment account"
        description="School settlement account for online fee collection"
        actions={
          pending ? (
            <Badge variant="warning">Awaiting approval</Badge>
          ) : replacement ? (
            <Badge variant="warning">New account awaiting approval</Badge>
          ) : changeRequested ? (
            <Badge variant="warning">Change requested</Badge>
          ) : configured ? (
            <Badge variant="success">Configured</Badge>
          ) : query.isSuccess ? (
            <Badge variant="warning">Not set</Badge>
          ) : undefined
        }
      />

      <Card>
        <CardBody className="space-y-5">
          {query.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
          {query.isError ? (
            <p role="alert" className="text-sm text-danger-ink">
              Could not load the payment account.{" "}
              <button
                type="button"
                className="font-medium underline underline-offset-2"
                onClick={() => void query.refetch()}
              >
                Try again
              </button>
            </p>
          ) : null}

          {configured && account ? (
            <>
              <dl className="divide-y divide-rule border-b border-rule text-sm">
                <Row label="Account name">
                  <span className="font-semibold">{account.account_name}</span>
                </Row>
                <Row label="Bank">
                  {account.bank_name}
                  {account.bank_code ? (
                    <span
                      className="ml-2 text-xs text-ink/70"
                      style={{ fontFamily: "var(--font-mono)" }}
                    >
                      {account.bank_code}
                    </span>
                  ) : null}
                </Row>
                <Row label="Account number">
                  {account.account_number ? (
                    <span style={{ fontFamily: "var(--font-mono)" }}>{account.account_number}</span>
                  ) : (
                    <span className="text-ink/70">
                      Not on record (added before Kowe kept the last four digits)
                    </span>
                  )}
                </Row>
              </dl>

              {pending ? (
                <p className="text-sm leading-relaxed text-ink/70">
                  The platform team checks the bank-registered name against your school before
                  online payments turn on. All school admins get an email when it is approved.
                </p>
              ) : changeRequested ? (
                <div className="space-y-2 rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning p-4 text-sm">
                  <p>
                    <strong>{replacement ? "New account awaiting approval" : "Change requested"}</strong>
                    {replacement ? ". Change requested" : ""}
                    {account.change_requested_at
                      ? ` on ${formatDay(account.change_requested_at.slice(0, 10))}`
                      : ""}
                    {account.change_requested_by_name ? ` by ${account.change_requested_by_name}` : ""}.
                  </p>
                  {account.change_request_note ? (
                    <p className="text-ink/80">“{account.change_request_note}”</p>
                  ) : null}
                  {replacement ? (
                    <p className="[overflow-wrap:anywhere]">
                      <span className="font-semibold">{replacement.account_name}</span>,{" "}
                      {replacement.bank_name}{" "}
                      <span style={{ fontFamily: "var(--font-mono)" }}>
                        {replacement.account_number}
                      </span>
                    </p>
                  ) : null}
                  <p className="leading-relaxed text-ink/80">
                    {replacement
                      ? "Parents can keep paying online. Fees settle to the current account above until the platform team approves the new one."
                      : replacing
                        ? canSubmit
                          ? "The platform team confirmed the change. Add the new bank details below. Fees keep settling to the current account until the new one is approved."
                          : "The platform team confirmed the change. A school admin can now add the new bank details. Fees keep settling to the current account until the new one is approved."
                        : "The platform team will confirm this with you, then let you add the new bank details here. Fees keep settling to this account until the new one is approved."}
                  </p>
                  {canSubmit ? (
                    <div className="pt-1">
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={withdrawChange.isPending}
                        onClick={() => withdrawChange.mutate()}
                      >
                        {withdrawChange.isPending
                          ? "Withdrawing…"
                          : replacement
                            ? "Keep the current account"
                            : "Withdraw request"}
                      </Button>
                    </div>
                  ) : null}
                  {withdrawChange.isError ? (
                    <p role="alert" className="text-danger-ink">
                      {formatApiError(withdrawChange.error, "Could not withdraw")}
                    </p>
                  ) : null}
                </div>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                  <p className="text-ink/70">Online payments settle to this account.</p>
                  {canSubmit ? (
                    <Button variant="secondary" size="sm" onClick={() => setAsking(true)}>
                      Request a change
                    </Button>
                  ) : (
                    <p className="text-ink/70">A school admin can ask to change it.</p>
                  )}
                </div>
              )}
            </>
          ) : query.isSuccess && !canSubmit ? (
            <p className="text-sm leading-relaxed text-ink/70">
              No settlement account yet. Only a school admin can add one. Parents pay at the
              bursar until it is set up and approved.
            </p>
          ) : null}

          {showForm ? (
            <form onSubmit={submit} noValidate className="space-y-5">
              {replacing ? (
                <h2
                  className="text-lg font-semibold"
                  style={{ fontFamily: "var(--font-heading)" }}
                >
                  New bank account
                </h2>
              ) : null}
              <p className="text-sm leading-relaxed text-ink/70">
                Choose the school&apos;s bank and enter the account number. We check the name
                with the bank before you save.{" "}
                {replacing
                  ? "Parents can keep paying online while this waits for approval."
                  : "Parents cannot pay online until this is approved."}
              </p>

              <div>
                <Label htmlFor="pa-bank">Bank</Label>
                <EntitySearchField
                  id="pa-bank"
                  value={bankCode}
                  onChange={(code) => {
                    setBankCode(code);
                    setConfirmedName(null);
                    edited();
                  }}
                  options={bankOptions}
                  loading={banks.isLoading}
                  disabled={banks.isError}
                  placeholder="Type the bank's name, e.g. GTBank"
                  emptyMessage="No bank by that name"
                  maxResults={40}
                  // The list is local: filter on every keystroke.
                  debounceMs={0}
                />
                {banks.isError ? (
                  <p role="alert" className="mt-1.5 text-sm text-danger-ink">
                    {formatApiError(banks.error, "Could not load the list of banks.")}{" "}
                    <button
                      type="button"
                      className="font-medium underline underline-offset-2"
                      onClick={() => void banks.refetch()}
                    >
                      Try again
                    </button>
                  </p>
                ) : null}
              </div>

              <div>
                <Label htmlFor="pa-number">Account number</Label>
                <Input
                  id="pa-number"
                  value={accountNumber}
                  onChange={(e) => {
                    setAccountNumber(digitsOnly(e.target.value, ACCOUNT_DIGITS));
                    setConfirmedName(null);
                    edited();
                  }}
                  inputMode="numeric"
                  autoComplete="off"
                  maxLength={ACCOUNT_DIGITS}
                  placeholder="10 digits"
                  aria-describedby="pa-number-status"
                  aria-invalid={(numberComplete && lookup.isError) || undefined}
                  className="tabular-nums"
                  style={{ fontFamily: "var(--font-mono)" }}
                />
                <div id="pa-number-status" aria-live="polite" className="mt-1.5 text-sm empty:mt-0">
                  {numberStatus}
                </div>
              </div>

              {resolvedName ? (
                <div className="rounded-[var(--radius-nb-sm)] border border-ink/25 bg-paper-tint p-4">
                  <p className="text-sm text-ink/70">Name on this account</p>
                  <p
                    className="mt-0.5 text-lg font-semibold [overflow-wrap:anywhere]"
                    style={{ fontFamily: "var(--font-heading)" }}
                  >
                    {resolvedName}
                  </p>
                  <label className="mt-2 flex min-h-11 cursor-pointer items-center gap-2.5 text-sm font-medium">
                    <input
                      type="checkbox"
                      className="size-4 shrink-0 accent-[var(--color-accent-1)]"
                      checked={confirmed}
                      onChange={(e) => {
                        setConfirmedName(e.target.checked ? resolvedName : null);
                        edited();
                      }}
                    />
                    This is the school&apos;s account
                  </label>
                  <p className="text-xs leading-relaxed text-ink/70">
                    Not the right name? Check the bank and the number. Fees will settle to this
                    account.
                  </p>
                </div>
              ) : null}

              {needsAuthenticator ? (
                <div className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning p-4 text-sm">
                  <p className="font-semibold">Set up your authenticator first</p>
                  <p className="mt-1 leading-relaxed text-ink/80">
                    Changing where fees are paid needs a code from an authenticator app on your
                    phone, and you have not set one up yet. It takes about a minute.
                  </p>
                  <Link
                    href="/profile"
                    className="mt-2 inline-block font-semibold underline underline-offset-2"
                  >
                    Set it up on your profile
                  </Link>
                </div>
              ) : (
                <div>
                  <Label htmlFor="pa-totp">Authenticator code</Label>
                  <Input
                    id="pa-totp"
                    value={totpCode}
                    onChange={(e) => {
                      setTotpCode(digitsOnly(e.target.value, CODE_DIGITS));
                      edited();
                    }}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={CODE_DIGITS}
                    placeholder="6-digit code"
                    aria-describedby="pa-totp-help"
                    className="max-w-[12rem] tabular-nums tracking-[0.2em]"
                    style={{ fontFamily: "var(--font-mono)" }}
                  />
                  <p id="pa-totp-help" className="mt-1.5 text-xs leading-relaxed text-ink/70">
                    From the authenticator app you use to sign in. Required to change where fees
                    are paid.
                  </p>
                </div>
              )}

              {error ? (
                <p role="alert" className="text-sm text-danger-ink">
                  {error}
                </p>
              ) : null}

              {!needsAuthenticator ? (
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                  <Button type="submit" disabled={!canSave}>
                    {save.isPending
                      ? "Saving…"
                      : replacing
                        ? "Submit new account"
                        : "Save payment account"}
                  </Button>
                  <p aria-live="polite" className="text-sm text-ink/70">
                    {save.isPending ? null : nextStep}
                  </p>
                </div>
              ) : null}
            </form>
          ) : null}
        </CardBody>
      </Card>

      <Modal
        open={asking}
        onClose={() => !requestChange.isPending && setAsking(false)}
        title="Change the bank account?"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setAsking(false)}
              disabled={requestChange.isPending}
            >
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={!reason.trim() || requestChange.isPending}
              onClick={() => requestChange.mutate()}
            >
              {requestChange.isPending ? "Sending…" : "Send request"}
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-sm">
          <p className="leading-relaxed text-ink/80">
            For safety, bank details aren&apos;t changed from here. The platform team gets your
            request, confirms it with the school, and then lets you add the new account. Fees keep
            going to the current account until the new one is approved.
          </p>
          <div>
            <Label htmlFor="pa-change-reason">Why does it need to change?</Label>
            <Textarea
              id="pa-change-reason"
              rows={3}
              maxLength={500}
              value={reason}
              placeholder="e.g. We moved to a new bank"
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
          {requestChange.isError ? (
            <p role="alert" className="text-danger-ink">
              {formatApiError(requestChange.error, "Could not send the request")}
            </p>
          ) : null}
        </div>
      </Modal>

      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </div>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-0.5 py-3 first:pt-0 sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-4">
      <dt className="text-ink/70">{label}</dt>
      <dd className="[overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}
