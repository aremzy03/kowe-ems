"use client";

import { useState, type FormEvent } from "react";
import { Button, Card, CardBody, CardHeader, CardTitle, Input, Label } from "@/components/ui";
import { changePassword } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import { clearSchoolSession } from "@/lib/auth/token-store";

/**
 * Change your own password. The API signs you out on every device, so on
 * success we drop the stored session and send you to sign in again.
 */
export function ChangePasswordCard() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const local: Record<string, string> = {};
    if (!current) local.current_password = "Enter your current password.";
    if (next.length < 8) local.new_password = "Use at least 8 characters.";
    if (next !== confirm) local.confirm = "Passwords do not match.";
    setErrors(local);
    if (Object.keys(local).length) return;

    setBusy(true);
    try {
      await changePassword(current, next);
      // Clear stored tokens without a React re-render (the page guard would
      // redirect to /login?next=… first), then load the login page fresh.
      clearSchoolSession();
      window.location.replace("/login?changed=1");
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        setErrors({
          ...mapped.fields,
          ...(mapped.form ? { form: mapped.form } : {}),
        });
      } else {
        setErrors({ form: err instanceof Error ? err.message : "Could not change password" });
      }
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">Change password</CardTitle>
      </CardHeader>
      <CardBody>
        <form className="space-y-4" onSubmit={onSubmit}>
          <div>
            <Label htmlFor="pw-current">Current password</Label>
            <Input
              id="pw-current"
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
            {errors.current_password ? (
              <p className="mt-1 text-sm text-danger-ink">{errors.current_password}</p>
            ) : null}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="pw-new">New password</Label>
              <Input
                id="pw-new"
                type="password"
                autoComplete="new-password"
                value={next}
                onChange={(e) => setNext(e.target.value)}
              />
              {errors.new_password ? (
                <p className="mt-1 text-sm text-danger-ink">{errors.new_password}</p>
              ) : null}
            </div>
            <div>
              <Label htmlFor="pw-confirm">Confirm new password</Label>
              <Input
                id="pw-confirm"
                type="password"
                autoComplete="new-password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
              />
              {errors.confirm ? <p className="mt-1 text-sm text-danger-ink">{errors.confirm}</p> : null}
            </div>
          </div>
          <p className="text-xs text-ink/70">
            At least 8 characters, not all numbers, and not a common password. You&apos;ll be
            signed out on every device and sign in again with the new one.
          </p>
          {errors.form ? <p className="text-sm text-danger-ink">{errors.form}</p> : null}
          <Button type="submit" disabled={busy}>
            {busy ? "Changing…" : "Change password"}
          </Button>
        </form>
      </CardBody>
    </Card>
  );
}
