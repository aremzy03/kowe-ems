"use client";

import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, CardBody, CardHeader, CardTitle, Input, Label } from "@/components/ui";
import {
  confirmTwoFactorReenroll,
  startTwoFactorReenroll,
  twoFactorStatus,
  type TwoFactorSetup,
} from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { formatApiError, mapDrfErrors } from "@/lib/api/errors";
import { formatDay } from "@/lib/format-date";

type Step = "idle" | "verify" | "scan";

function digits(value: string) {
  return value.replace(/\D/g, "").slice(0, 6);
}

/**
 * Your own two-factor sign-in (admins and bursars). "Set up again" moves it
 * to a new phone: password + a code from the current app, then scan and
 * confirm. The current app keeps working until the new one is confirmed.
 * Lost phone → another admin resets it from Staff.
 */
export function TwoFactorCard() {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ["auth", "2fa-status"], queryFn: twoFactorStatus });
  const [step, setStep] = useState<Step>("idle");
  const [password, setPassword] = useState("");
  const [oldCode, setOldCode] = useState("");
  const [newCode, setNewCode] = useState("");
  const [setup, setSetup] = useState<TwoFactorSetup | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  if (status.isLoading) {
    return null;
  }
  if (status.isError) {
    return (
      <Card>
        <CardBody>
          <p className="text-sm text-danger-ink">
            {formatApiError(status.error, "Could not load two-factor status")}
          </p>
        </CardBody>
      </Card>
    );
  }
  const s = status.data;
  if (!s || !s.applies_to_role) return null;

  function reset() {
    setStep("idle");
    setPassword("");
    setOldCode("");
    setNewCode("");
    setSetup(null);
    setError(null);
  }

  async function begin(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const data = await startTwoFactorReenroll(password, s?.enrolled ? oldCode : undefined);
      setSetup(data);
      setStep("scan");
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        setError(
          mapped.fields.current_password ?? mapped.fields.totp_code ?? mapped.form ?? err.message,
        );
      } else {
        setError(err instanceof Error ? err.message : "Could not start setup");
      }
    } finally {
      setBusy(false);
    }
  }

  async function confirm(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const next = await confirmTwoFactorReenroll(newCode);
      queryClient.setQueryData(["auth", "2fa-status"], next);
      reset();
      setDone(true);
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        setError(mapped.fields.totp_code ?? mapped.form ?? err.message);
      } else {
        setError(err instanceof Error ? err.message : "Could not confirm");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Two-factor sign-in</CardTitle>
      </CardHeader>
      <CardBody className="space-y-4">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          {s.enrolled ? (
            <>
              <Badge variant="success">On</Badge>
              <span className="text-ink/75">
                Set up {formatDay(s.enrolled_at)}
                {s.last_used_at ? ` · last used ${formatDay(s.last_used_at)}` : ""}
              </span>
            </>
          ) : (
            <>
              <Badge variant="warning">Not set up</Badge>
              <span className="text-ink/75">
                {s.enforced
                  ? "You'll be asked to set it up at your next sign-in."
                  : "Admins and bursars sign in with a code from an authenticator app."}
              </span>
            </>
          )}
        </div>
        {done ? (
          <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-success px-3 py-2 text-sm">
            Your new authenticator app is set up. The old one no longer works.
          </p>
        ) : null}

        {step === "idle" ? (
          <div className="space-y-2">
            <Button
              variant="secondary"
              onClick={() => {
                setDone(false);
                setStep("verify");
              }}
            >
              {s.enrolled ? "Set up again" : "Set up now"}
            </Button>
            {s.enrolled ? (
              <p className="text-xs text-ink/70">
                Use this when moving to a new phone. Lost your phone? Ask another admin to reset
                your two-factor sign-in from the Staff page.
              </p>
            ) : null}
          </div>
        ) : null}

        {step === "verify" ? (
          <form className="space-y-4" onSubmit={begin}>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <Label htmlFor="tf-password">Your password</Label>
                <Input
                  id="tf-password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              {s.enrolled ? (
                <div>
                  <Label htmlFor="tf-old">Code from your current app</Label>
                  <Input
                    id="tf-old"
                    inputMode="numeric"
                    maxLength={6}
                    placeholder="123456"
                    value={oldCode}
                    onChange={(e) => setOldCode(digits(e.target.value))}
                    style={{ fontFamily: "var(--font-mono)" }}
                  />
                </div>
              ) : null}
            </div>
            {error ? <p className="text-sm text-danger-ink">{error}</p> : null}
            <div className="flex gap-2">
              <Button
                type="submit"
                disabled={busy || !password || (s.enrolled && oldCode.length !== 6)}
              >
                {busy ? "Checking…" : "Continue"}
              </Button>
              <Button type="button" variant="ghost" onClick={reset} disabled={busy}>
                Cancel
              </Button>
            </div>
          </form>
        ) : null}

        {step === "scan" && setup ? (
          <form className="space-y-4" onSubmit={confirm}>
            <div className="flex flex-col items-start gap-4 sm:flex-row">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={setup.qr_code}
                alt="QR code for your authenticator app"
                className="h-40 w-40 rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-paper"
              />
              <div className="space-y-2 text-sm">
                <p>
                  {s.enrolled
                    ? "Scan this with the authenticator app on your new phone."
                    : "Scan this with an authenticator app on your phone (for example Google Authenticator or Microsoft Authenticator)."}
                </p>
                <p className="text-ink/70">Or enter this key:</p>
                <code
                  className="inline-block rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-paper px-2 py-1 leading-relaxed"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  {setup.secret.match(/.{1,4}/g)?.join(" ")}
                </code>
              </div>
            </div>
            <div className="max-w-xs">
              <Label htmlFor="tf-new">Code from the new app</Label>
              <Input
                id="tf-new"
                inputMode="numeric"
                maxLength={6}
                placeholder="123456"
                value={newCode}
                onChange={(e) => setNewCode(digits(e.target.value))}
                style={{ fontFamily: "var(--font-mono)" }}
              />
            </div>
            {error ? <p className="text-sm text-danger-ink">{error}</p> : null}
            <div className="flex gap-2">
              <Button type="submit" disabled={busy || newCode.length !== 6}>
                {busy ? "Confirming…" : "Confirm new app"}
              </Button>
              <Button type="button" variant="ghost" onClick={reset} disabled={busy}>
                Cancel
              </Button>
            </div>
          </form>
        ) : null}
      </CardBody>
    </Card>
  );
}
