"use client";

import { useState } from "react";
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
import { Modal, Toast } from "@/components/ui/client";
import { financeApi } from "@/lib/api/finance";
import { ApiRequestError } from "@/lib/api/client";
import { formatApiError, mapDrfErrors } from "@/lib/api/errors";
import { formatDay } from "@/lib/format-date";
import { useAppSession } from "@/lib/auth/use-app-session";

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
};

type PaymentAccountResponse = {
  onboarded?: boolean;
  detail?: string;
  account?: SettlementAccount;
};

export function PaymentAccountPanel() {
  const queryClient = useQueryClient();
  const { role } = useAppSession();
  const canSubmit = role === "admin";
  const [bankCode, setBankCode] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [totpCode, setTotpCode] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");

  const query = useQuery({
    queryKey: ["finance", "payment-account"],
    queryFn: () => financeApi.paymentAccount.get() as Promise<PaymentAccountResponse>,
  });

  const save = useMutation({
    mutationFn: () =>
      financeApi.paymentAccount.save({
        bank_code: bankCode.trim(),
        account_number: accountNumber.trim(),
        totp_code: totpCode.trim(),
      }),
    onSuccess: () => {
      setToast("Bank details submitted for approval.");
      setError(null);
      setBankCode("");
      setAccountNumber("");
      setTotpCode("");
      void queryClient.invalidateQueries({
        queryKey: ["finance", "payment-account"],
      });
    },
    onError: (err) => {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        setError(mapped.form ?? mapped.fields.totp_code ?? err.message);
      } else {
        setError(err instanceof Error ? err.message : "Save failed");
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
      setToast("Change request withdrawn.");
      void refresh();
    },
  });

  const account = query.data?.onboarded ? query.data.account : undefined;
  const configured = Boolean(account?.subaccount_code || account?.is_verified);
  const pending = configured && account?.approval_status === "pending_approval";
  const changeRequested = Boolean(account?.change_requested_at);

  return (
    <div className="mx-auto w-full max-w-lg">
      <PageHeader
        title="Payment account"
        description="School settlement account for online fee collection"
        actions={
          pending ? (
            <Badge variant="warning">Awaiting approval</Badge>
          ) : changeRequested ? (
            <Badge variant="warning">Change requested</Badge>
          ) : configured ? (
            <Badge variant="success">Configured</Badge>
          ) : (
            <Badge variant="warning">Not set</Badge>
          )
        }
      />

      <Card>
        <CardBody className="space-y-4">
          {query.isLoading ? (
            <p className="text-sm text-ink/70">Loading…</p>
          ) : null}
          {query.isError ? (
            <p className="text-sm text-danger">Could not load the payment account.</p>
          ) : null}

          {configured && account ? (
            <dl className="space-y-2 text-sm">
              <div>
                <dt className="text-ink/70">Account name</dt>
                <dd className="font-semibold">{account.account_name}</dd>
              </div>
              <div>
                <dt className="text-ink/70">Bank</dt>
                <dd>{account.bank_name}</dd>
              </div>
              <div>
                <dt className="text-ink/70">Account number</dt>
                <dd style={{ fontFamily: "var(--font-mono)" }}>
                  {account.account_number || (
                    <span className="font-[family-name:var(--font-body)] text-ink/60">
                      Not on record (added before Kowe kept the last four digits)
                    </span>
                  )}
                </dd>
              </div>
              <div>
                <dt className="text-ink/70">Bank code</dt>
                <dd style={{ fontFamily: "var(--font-mono)" }}>{account.bank_code}</dd>
              </div>
              {pending ? (
                <p className="text-ink/70">
                  The platform team checks the bank-registered name against your school before
                  online payments turn on. All school admins get an email when it is approved.
                </p>
              ) : changeRequested ? (
                <div className="space-y-2 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning p-3">
                  <p>
                    <strong>Change requested</strong>
                    {account.change_requested_at ? ` on ${formatDay(account.change_requested_at.slice(0, 10))}` : ""}
                    {account.change_requested_by_name ? ` by ${account.change_requested_by_name}` : ""}.
                  </p>
                  {account.change_request_note ? (
                    <p className="text-ink/80">“{account.change_request_note}”</p>
                  ) : null}
                  <p className="text-ink/70">
                    Fees keep settling to this account until the platform team confirms with you and
                    releases it. Then you add the new bank details here, and online payment restarts
                    once they are approved.
                  </p>
                  {canSubmit ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={withdrawChange.isPending}
                      onClick={() => withdrawChange.mutate()}
                    >
                      {withdrawChange.isPending ? "Withdrawing…" : "Withdraw request"}
                    </Button>
                  ) : null}
                  {withdrawChange.isError ? (
                    <p className="text-danger">{formatApiError(withdrawChange.error, "Could not withdraw")}</p>
                  ) : null}
                </div>
              ) : (
                <div className="space-y-3">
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
            </dl>
          ) : !canSubmit ? (
            <p className="text-sm text-ink/70">
              No settlement account yet. Only a school admin can add one.
              Parents pay at the bursar until it is set up and approved.
            </p>
          ) : (
            <>
              <p className="text-sm text-ink/70">
                Verify the school bank account with Paystack. Parents cannot pay
                online until this is saved.
              </p>
              <div className="space-y-1.5">
                <Label htmlFor="pa-bank-code">Bank code</Label>
                <Input
                  id="pa-bank-code"
                  value={bankCode}
                  onChange={(e) => setBankCode(e.target.value)}
                  placeholder="057"
                  style={{ fontFamily: "var(--font-mono)" }}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pa-number">Account number</Label>
                <Input
                  id="pa-number"
                  value={accountNumber}
                  onChange={(e) => setAccountNumber(e.target.value)}
                  inputMode="numeric"
                  style={{ fontFamily: "var(--font-mono)" }}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pa-totp">Authenticator code</Label>
                <Input
                  id="pa-totp"
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  placeholder="6-digit code"
                  style={{ fontFamily: "var(--font-mono)" }}
                />
                <p className="text-xs text-ink/60">
                  Required to change where fees are paid. Set up two-factor
                  authentication first if you have not.
                </p>
              </div>
              {error ? <p className="text-sm text-danger">{error}</p> : null}
              <Button
                onClick={() => save.mutate()}
                disabled={
                  save.isPending ||
                  !bankCode.trim() ||
                  !accountNumber.trim() ||
                  totpCode.trim().length < 6
                }
              >
                {save.isPending ? "Saving…" : "Save payment account"}
              </Button>
            </>
          )}
        </CardBody>
      </Card>

      <Modal
        open={asking}
        onClose={() => !requestChange.isPending && setAsking(false)}
        title="Change the bank account?"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setAsking(false)} disabled={requestChange.isPending}>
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
          <p className="text-ink/80">
            For safety, bank details aren&apos;t changed from here. The platform team gets your
            request, confirms it with the school, and then lets you add the new account. Fees keep
            going to the current account until then.
          </p>
          <div className="space-y-1.5">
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
            <p className="text-danger">{formatApiError(requestChange.error, "Could not send the request")}</p>
          ) : null}
        </div>
      </Modal>

      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </div>
  );
}
