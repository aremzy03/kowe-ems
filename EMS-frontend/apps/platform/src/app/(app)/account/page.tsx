"use client";

import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button, Card, CardBody, Input, Label, PageHeader } from "@/components/ui";
import { AnalyticsPreferenceCard } from "@/components/account/AnalyticsPreferenceCard";
import { changePassword } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { clearPlatformSession } from "@/lib/auth/token-store";

const schema = z
  .object({
    current_password: z.string().min(1, "Enter your current password"),
    new_password: z.string().min(8, "Use at least 8 characters"),
    confirm: z.string(),
  })
  .refine((v) => v.new_password === v.confirm, {
    message: "Passwords do not match",
    path: ["confirm"],
  });
type FormValues = z.infer<typeof schema>;

export default function AccountPage() {
  const { displayName } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { current_password: "", new_password: "", confirm: "" },
  });

  async function onSubmit(values: FormValues) {
    setFormError(null);
    try {
      await changePassword(values.current_password, values.new_password);
      // The API revoked every refresh token, including this one. Clear the
      // stored tokens without re-rendering the shell (its own redirect would
      // drop the ?changed notice), then leave.
      clearPlatformSession();
      window.location.assign("/login?changed=1");
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        let placed = false;
        for (const key of ["current_password", "new_password"] as const) {
          if (mapped.fields[key]) {
            setError(key, { message: mapped.fields[key] });
            placed = true;
          }
        }
        if (!placed) setFormError(mapped.form ?? err.message);
      } else {
        setFormError(err instanceof Error ? err.message : "Could not change password");
      }
    }
  }

  return (
    <div className="max-w-xl">
      <PageHeader
        title="Account"
        description={displayName ? `Signed in as ${displayName}.` : undefined}
      />
      <Card>
        <CardBody className="space-y-4">
          <div>
            <h2 className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
              Change password
            </h2>
            <p className="mt-1 text-sm text-ink/70">
              You&apos;ll be signed out on every device, including this one.
            </p>
          </div>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            <div>
              <Label htmlFor="current_password">Current password</Label>
              <Input
                id="current_password"
                type="password"
                autoComplete="current-password"
                {...register("current_password")}
              />
              {errors.current_password ? (
                <p className="mt-1 text-sm text-danger-ink">{errors.current_password.message}</p>
              ) : null}
            </div>
            <div>
              <Label htmlFor="new_password">New password</Label>
              <Input
                id="new_password"
                type="password"
                autoComplete="new-password"
                {...register("new_password")}
              />
              {errors.new_password ? (
                <p className="mt-1 text-sm text-danger-ink">{errors.new_password.message}</p>
              ) : null}
            </div>
            <div>
              <Label htmlFor="confirm">Confirm new password</Label>
              <Input
                id="confirm"
                type="password"
                autoComplete="new-password"
                {...register("confirm")}
              />
              {errors.confirm ? (
                <p className="mt-1 text-sm text-danger-ink">{errors.confirm.message}</p>
              ) : null}
            </div>
            {formError ? <p className="text-sm font-medium text-danger-ink">{formError}</p> : null}
            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? "Saving…" : "Change password"}
            </Button>
          </form>
        </CardBody>
      </Card>
      <div className="mt-6">
        <AnalyticsPreferenceCard />
      </div>
    </div>
  );
}
