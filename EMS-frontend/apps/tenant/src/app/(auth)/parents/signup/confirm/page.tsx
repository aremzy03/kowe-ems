"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { AuthShell } from "@/components/layout/AuthShell";
import { Button, Input, Label } from "@/components/ui";
import { confirmParentSignup } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";

const schema = z.object({
  password: z
    .string()
    .refine((v) => v === "" || v.length >= 8, "Password must be at least 8 characters"),
});

type FormValues = z.infer<typeof schema>;

function ConfirmSignupForm() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const token = searchParams.get("token") ?? "";
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { password: "" },
  });

  async function onSubmit(values: FormValues) {
    setFormError(null);
    if (!token) {
      setFormError("Missing confirmation token. Open the link from your email.");
      return;
    }
    try {
      await confirmParentSignup({
        token,
        ...(values.password ? { password: values.password } : {}),
      });
      router.push("/login");
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        if (mapped.fields.password) {
          setError("password", { message: mapped.fields.password });
        }
        setFormError(mapped.fields.token ?? mapped.form ?? err.message);
      } else {
        setFormError(err instanceof Error ? err.message : "Confirmation failed");
      }
    }
  }

  return (
    <AuthShell>
      <div className="rounded-[var(--radius-nb-lg)] border-[3.5px] border-ink bg-paper-card p-6 shadow-nb-lg sm:p-8">
        <p
          className="mb-1 text-sm text-accent-1"
          style={{ fontFamily: "var(--font-accent)" }}
        >
          Parent account
        </p>
        <h1
          className="text-3xl font-bold"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          Finish signing up
        </h1>
        <p className="mt-2 text-ink/75">
          Choose a password for your account. If this email already has a Kowe
          account (for example at another school), leave it blank and sign in
          with your existing password.
        </p>

        <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-4">
          <div>
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              autoComplete="new-password"
              {...register("password")}
            />
            {errors.password ? (
              <p className="mt-1 text-sm text-danger">{errors.password.message}</p>
            ) : null}
          </div>
          {formError ? (
            <p className="text-sm font-medium text-danger">{formError}</p>
          ) : null}
          <Button type="submit" className="w-full" size="lg" disabled={isSubmitting}>
            {isSubmitting ? "Confirming…" : "Create account"}
          </Button>
        </form>

        <p className="mt-4">
          <Link href="/login" className="text-sm font-semibold text-ink underline">
            Back to login
          </Link>
        </p>
      </div>
    </AuthShell>
  );
}

export default function ConfirmParentSignupPage() {
  return (
    <Suspense
      fallback={
        <AuthShell>
          <p className="text-center text-ink/70">Loading…</p>
        </AuthShell>
      }
    >
      <ConfirmSignupForm />
    </Suspense>
  );
}
