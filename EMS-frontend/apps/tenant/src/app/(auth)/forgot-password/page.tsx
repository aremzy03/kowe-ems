"use client";

import Link from "next/link";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { AuthShell } from "@/components/layout/AuthShell";
import { Button, Input, Label } from "@/components/ui";
import { requestPasswordReset } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";

const schema = z.object({ email: z.string().email("Enter a valid email") });
type FormValues = z.infer<typeof schema>;

export default function ForgotPasswordPage() {
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { email: "" } });

  async function onSubmit(values: FormValues) {
    setFormError(null);
    try {
      await requestPasswordReset(values.email);
      setSentTo(values.email);
    } catch (err) {
      setFormError(
        err instanceof ApiRequestError
          ? (mapDrfErrors(err.data).form ?? err.message)
          : err instanceof Error
            ? err.message
            : "Request failed",
      );
    }
  }

  return (
    <AuthShell>
      <div className="mb-6 text-center">
        <h1
          className="text-xl font-bold tracking-tight"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          Reset your password
        </h1>
        <p className="mt-2 text-ink/75">
          We&apos;ll email a link to choose a new password. It works for staff and parent accounts.
        </p>
      </div>
      <div className="rounded-[var(--radius-nb-lg)] border-[3.5px] border-ink bg-paper-card p-6 shadow-nb-lg">
        {sentTo ? (
          <p className="text-ink/80">
            If <span className="font-semibold">{sentTo}</span> has an account, a reset link
            is on its way. The link stops working once it is used.
          </p>
        ) : (
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            <div>
              <Label htmlFor="email">Email</Label>
              <Input id="email" type="email" autoComplete="username" {...register("email")} />
              {errors.email ? (
                <p className="mt-1 text-sm text-danger-ink">{errors.email.message}</p>
              ) : null}
            </div>
            {formError ? (
              <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-danger bg-danger/10 px-3 py-2 text-sm">
                {formError}
              </p>
            ) : null}
            <Button type="submit" className="w-full" size="lg" disabled={isSubmitting}>
              {isSubmitting ? "Sending…" : "Email me a link"}
            </Button>
          </form>
        )}
      </div>
      <p className="mt-5 text-center text-sm">
        <Link href="/login" className="font-semibold text-ink underline">
          Back to sign-in
        </Link>
      </p>
    </AuthShell>
  );
}
