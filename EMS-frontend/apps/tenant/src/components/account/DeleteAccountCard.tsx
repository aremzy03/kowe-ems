"use client";

import { useState, type FormEvent } from "react";
import { Button, Card, CardBody, CardHeader, CardTitle, Input, Label } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { deleteMyAccount } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import { clearSchoolSession } from "@/lib/auth/token-store";

const FORM_ID = "delete-account";

/** For parents. Staff are deleted by a school admin, on the Staff page. */
export function DeleteAccountCard() {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [askCode, setAskCode] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  function close() {
    if (busy) return;
    setOpen(false);
    setPassword("");
    setCode("");
    setErrors({});
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setErrors({});
    setBusy(true);
    try {
      await deleteMyAccount(password, code.trim());
      // As after a password change: drop the session, then load login fresh.
      clearSchoolSession();
      window.location.replace("/login?deleted=1");
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        if (mapped.fields.totp_code) setAskCode(true);
        setErrors({ ...mapped.fields, ...(mapped.form ? { form: mapped.form } : {}) });
      } else {
        setErrors({ form: err instanceof Error ? err.message : "Could not delete your account" });
      }
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">Delete account</CardTitle>
      </CardHeader>
      <CardBody className="space-y-4">
        <p className="text-sm text-ink/80">
          Removes your sign-in and personal details from Kowe. Your child&apos;s school keeps its own records.
        </p>
        <Button variant="secondary" onClick={() => setOpen(true)}>
          Delete my account
        </Button>
      </CardBody>

      <Modal
        open={open}
        onClose={close}
        title="Delete your account?"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={close} disabled={busy}>
              Cancel
            </Button>
            <Button type="submit" form={FORM_ID} variant="destructive" size="sm" disabled={busy || !password}>
              {busy ? "Deleting\u2026" : "Delete account"}
            </Button>
          </>
        }
      >
        <form id={FORM_ID} className="space-y-4" onSubmit={onSubmit}>
          <p className="text-sm text-ink/80">
            This cannot be undone. You will lose access to every school you belong to on Kowe, including results,
            receipts and online payments. Download any receipts you need first.
          </p>
          <div>
            <Label htmlFor="del-password">Your password</Label>
            <Input
              id="del-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            {errors.password ? <p className="mt-1 text-sm text-danger-ink">{errors.password}</p> : null}
          </div>
          {askCode ? (
            <div>
              <Label htmlFor="del-code">Code from your authenticator app</Label>
              <Input
                id="del-code"
                inputMode="numeric"
                autoComplete="one-time-code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
              {errors.totp_code ? <p className="mt-1 text-sm text-danger-ink">{errors.totp_code}</p> : null}
            </div>
          ) : null}
          {errors.form ? (
            <p role="alert" className="text-sm font-medium text-danger-ink">
              {errors.form}
            </p>
          ) : null}
        </form>
      </Modal>
    </Card>
  );
}
