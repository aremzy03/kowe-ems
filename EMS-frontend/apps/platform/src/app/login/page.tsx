"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { AuthShell } from "@/components/layout/AuthShell";
import { Button, Input, Label } from "@/components/ui";
import {
  applyAuthSuccess,
  applyPreAuthChallenge,
  isPlatformAdminRole,
  login,
} from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";

const schema = z.object({
  email: z.string().email(),
  password: z.string().min(1),
});

type FormValues = z.infer<typeof schema>;

const SCHOOL_ACCOUNT_MESSAGE =
  "This account is not a platform admin. Use the school subdomain UI.";

function PlatformLoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const notice =
    params.get("reset") === "1"
      ? "Password updated. Sign in with your new password."
      : params.get("changed") === "1"
        ? "Password changed. Sign in again with your new password."
        : null;
  const { setSession } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { email: "", password: "" },
  });

  async function onSubmit(values: FormValues) {
    setFormError(null);
    try {
      const data = await login(values.email, values.password);
      if (data.requires_2fa && data.pre_auth_token) {
        if (data.role && !isPlatformAdminRole(data.role)) {
          setFormError(SCHOOL_ACCOUNT_MESSAGE);
          return;
        }
        applyPreAuthChallenge(data);
        router.push(data.enrollment_required ? "/2fa/setup" : "/2fa/verify");
        return;
      }
      if (data.access && isPlatformAdminRole(data.role)) {
        applyAuthSuccess(data);
        setSession(data.access, data.role, data.me);
        router.push("/");
        return;
      }
      setFormError(
        data.role && !isPlatformAdminRole(data.role)
          ? SCHOOL_ACCOUNT_MESSAGE
          : "Unexpected login response.",
      );
    } catch (err) {
      if (err instanceof ApiRequestError) {
        setFormError(mapDrfErrors(err.data).form ?? err.detail ?? err.message);
      } else {
        setFormError(err instanceof Error ? err.message : "Login failed");
      }
    }
  }

  return (
    <AuthShell>
      <div className="mb-6 text-center">
        <h1
          className="text-xl font-bold tracking-tight"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          Platform sign-in
        </h1>
        <p className="mt-2 text-ink/75">Sign in with your platform operator account.</p>
      </div>
      <div className="rounded-[var(--radius-nb-lg)] border-[3.5px] border-ink bg-paper-card p-6 shadow-nb-lg">
        {notice ? (
          <p className="mb-4 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-success px-3 py-2 text-sm">
            {notice}
          </p>
        ) : null}
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" autoComplete="username" {...register("email")} />
          </div>
          <div>
            <div className="flex items-baseline justify-between gap-3">
              <Label htmlFor="password">Password</Label>
              <Link href="/forgot-password" className="text-sm font-medium text-ink/75 underline">
                Forgot password?
              </Link>
            </div>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              {...register("password")}
            />
          </div>
          {formError ? (
            <p role="alert" className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-danger bg-danger/10 px-3 py-2 text-sm">
              {formError}
            </p>
          ) : null}
          <Button type="submit" className="w-full" size="lg" disabled={isSubmitting}>
            {isSubmitting ? "Signing in…" : "Sign in"}
          </Button>
        </form>
      </div>
    </AuthShell>
  );
}

export default function PlatformLoginPage() {
  return (
    <Suspense fallback={null}>
      <PlatformLoginForm />
    </Suspense>
  );
}
