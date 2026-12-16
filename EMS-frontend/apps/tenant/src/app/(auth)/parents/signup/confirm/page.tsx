"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { AuthShell } from "@/components/layout/AuthShell";
import {
  Button,
  buttonClass,
  Input,
  Label,
} from "@/components/ui";
import {
  confirmParentSignup,
  startSignupSession,
  type ConfirmParentSignupResponse,
} from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors, formatApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatCode } from "@/lib/parent/linking-codes";

const schema = z.object({
  password: z
    .string()
    .refine((v) => v === "" || v.length >= 8, "Password must be at least 8 characters"),
});

type FormValues = z.infer<typeof schema>;

function ConfirmSignupForm() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const { setSession } = useAuth();
  const token = searchParams.get("token") ?? "";
  const [formError, setFormError] = useState<string | null>(null);
  const [done, setDone] = useState<ConfirmParentSignupResponse | null>(null);
  // Where a signed-in parent continues to; null means "sign in".
  const [home, setHome] = useState<string | null>(null);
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
      const result = await confirmParentSignup({
        token,
        ...(values.password ? { password: values.password } : {}),
      });
      const next = startSignupSession(result.session, setSession);
      // Signed in and every code linked: nothing left to read here.
      if (next && !(result.not_linked ?? []).length) {
        router.push(next);
        return;
      }
      setHome(next);
      setDone(result);
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        if (mapped.fields.password) {
          setError("password", { message: mapped.fields.password });
        }
        setFormError(mapped.fields.token ?? mapped.form ?? formatApiError(err, "Could not confirm your email"));
      } else {
        setFormError(formatApiError(err, "Could not confirm your email"));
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
          {done ? "Your account is ready" : "Finish signing up"}
        </h1>
        {done ? (
          <SignupDone result={done} home={home} />
        ) : (
          <>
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
                <p className="mt-1 text-sm text-danger-ink">{errors.password.message}</p>
              ) : null}
            </div>
            {formError ? (
              <p role="alert" className="text-sm font-medium text-danger-ink">{formError}</p>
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
          </>
        )}
      </div>
    </AuthShell>
  );
}

function SignupDone({
  result,
  home,
}: {
  result: ConfirmParentSignupResponse;
  /** Set when the signup also signed the parent in. */
  home: string | null;
}) {
  const linked = result.linked ?? [];
  const notLinked = result.not_linked ?? [];
  const names = linked.map((c) => c.name);
  const joined =
    names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
  return (
    <div className="mt-6 space-y-4">
      {linked.length ? (
        <div className="rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-success/15 px-4 py-3 shadow-nb-sm">
          <p className="font-semibold text-ink">Linked {joined}.</p>
          <p className="mt-1 text-sm text-ink/70">
            {home
              ? "You can now see fees, results and attendance."
              : "Sign in to see fees, results and attendance."}
          </p>
        </div>
      ) : (
        <p className="text-ink/75">
          {home ? "You're signed in." : "Sign in with your existing password to get started."}
        </p>
      )}
      {notLinked.length ? (
        <div className="rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-wash-warning px-4 py-3">
          <p className="font-semibold text-ink">
            {notLinked.length === 1 ? "One code didn't work" : `${notLinked.length} codes didn't work`}
          </p>
          <ul className="mt-1 space-y-0.5 text-sm text-ink/75">
            {notLinked.map((c) => (
              <li key={c.code}>
                <span style={{ fontFamily: "var(--font-mono)" }}>{formatCode(c.code)}</span>: already
                used or expired.
              </li>
            ))}
          </ul>
          <p className="mt-2 text-sm text-ink/75">
            Ask the school for a new code, then use Link student
            {home ? " from your home page." : " after you sign in."}
          </p>
        </div>
      ) : null}
      <Link href={home ?? "/login"} className={buttonClass({ size: "lg", className: "w-full" })}>
        {home ? "Continue" : "Sign in"}
      </Link>
    </div>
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
