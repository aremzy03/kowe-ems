"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { AuthShell } from "@/components/layout/AuthShell";
import { Button, Input, Label } from "@/components/ui";
import { cn } from "@/lib/cn";
import {
  applyAuthSuccess,
  applyPreAuthChallenge,
  login,
  navigateAfterAuth,
} from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import { track } from "@/lib/analytics";
import { MARKETING_URL, PLATFORM_ORIGIN } from "@/lib/api/config";
import { useAuth } from "@/lib/auth/auth-provider";
import { parseCodes, savePendingCodes } from "@/lib/parent/linking-codes";
import {
  LOGIN_ROLE_OPTIONS,
  MOCK_USERS,
  type MockRole,
} from "@/lib/mocks/session";
import { beginMockLogin } from "@/lib/mocks/session-client";

const schema = z.object({
  email: z.string().email("Enter a valid email"),
  password: z.string().min(1, "Password is required"),
});

type FormValues = z.infer<typeof schema>;

const roleAccent: Partial<Record<MockRole, string>> = {
  bursar: "border-t-[6px] border-t-accent-2",
  admin: "border-t-[6px] border-t-accent-1",
};

const useMocks = process.env.NEXT_PUBLIC_USE_MOCKS === "true";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { setSession } = useAuth();
  // Linking codes from a parent invite link; the parent home links them.
  const codes = parseCodes(searchParams.get("codes"));
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    // Self-serve signup sends a refused /welcome hand-off here with the email.
    defaultValues: { email: searchParams.get("email") ?? "", password: "" },
  });

  async function onSubmit(values: FormValues) {
    setFormError(null);
    try {
      const data = await login(values.email, values.password);
      if (data.requires_2fa && data.pre_auth_token) {
        applyPreAuthChallenge(data);
        if (data.enrollment_required) {
          router.push("/2fa/setup");
        } else {
          router.push("/2fa/verify");
        }
        return;
      }
      if (data.access && data.role) {
        applyAuthSuccess(data);
        setSession(data.access, data.role, data.me);
        if (data.role === "parent") savePendingCodes(codes);
        navigateAfterAuth(data.role, router, searchParams.get("next"));
        return;
      }
      setFormError("Unexpected login response. Try again.");
    } catch (err) {
      if (err instanceof ApiRequestError && err.status >= 400 && err.status < 500) {
        // 429: the account is locked after too many attempts (accounts.lockout).
        const reason =
          err.status === 429 ? "locked" : err.status === 400 || err.status === 401 ? "credentials" : "other";
        track("login_failed", { reason });
      }
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        if (mapped.fields.email) setError("email", { message: mapped.fields.email });
        if (mapped.fields.password)
          setError("password", { message: mapped.fields.password });
        setFormError(mapped.form ?? err.message);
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
          School sign-in
        </h1>
        <p className="mt-2 text-ink/75">
          Sign in on your school subdomain with your school email and password.
        </p>
      </div>

      <div className="rounded-[var(--radius-nb-lg)] border-[3.5px] border-ink bg-paper-card p-6 shadow-nb-lg">
        {searchParams.get("reset") || searchParams.get("changed") ? (
          <p className="mb-4 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-success px-3 py-2 text-sm font-medium">
            Password updated. Sign in with your new password.
          </p>
        ) : null}
        {searchParams.get("continue") ? (
          <p className="mb-4 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-info px-3 py-2 text-sm font-medium">
            Your school is ready. Sign in to continue.
          </p>
        ) : null}
        {codes.length ? (
          <p className="mb-4 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-info px-3 py-2 text-sm font-medium">
            Sign in and we&apos;ll link {codes.length > 1 ? "your children" : "your child"} to your account.
          </p>
        ) : null}
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="username"
              {...register("email")}
            />
            {errors.email ? (
              <p className="mt-1 text-sm text-danger-ink">{errors.email.message}</p>
            ) : null}
          </div>
          <div>
            <div className="flex items-baseline justify-between gap-2">
              <Label htmlFor="password">Password</Label>
              <Link href="/forgot-password" className="text-sm font-semibold text-accent-1-ink underline">
                Forgot password?
              </Link>
            </div>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              {...register("password")}
            />
            {errors.password ? (
              <p className="mt-1 text-sm text-danger-ink">{errors.password.message}</p>
            ) : null}
          </div>
          {formError ? (
            <p role="alert" className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-danger bg-danger/10 px-3 py-2 text-sm font-medium text-ink">
              {formError}
            </p>
          ) : null}
          <Button type="submit" className="w-full" size="lg" disabled={isSubmitting}>
            {isSubmitting ? "Signing in…" : "Sign in"}
          </Button>
        </form>

        {useMocks ? (
          <div className="mt-6 border-t-[2.5px] border-ink pt-5">
            <h2
              className="mb-3 text-lg font-bold"
              style={{ fontFamily: "var(--font-heading)" }}
            >
              Quick pick (dev mocks)
            </h2>
            <div className="flex flex-col gap-2">
              {LOGIN_ROLE_OPTIONS.filter((o) => o.role !== "platform_admin").map(
                (option) => (
                  <button
                    key={option.role}
                    type="button"
                    onClick={() => beginMockLogin(option.role)}
                    className={cn(
                      "nb-interactive rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-paper px-4 py-3 text-left shadow-nb hover:shadow-nb-lg",
                      roleAccent[option.role] ?? "",
                    )}
                  >
                    <span
                      className="block font-bold"
                      style={{ fontFamily: "var(--font-heading)" }}
                    >
                      Continue as {option.label}
                    </span>
                    <span className="text-sm text-ink/70">
                      {option.description} ·{" "}
                      <span style={{ fontFamily: "var(--font-mono)" }}>
                        {MOCK_USERS[option.role].email}
                      </span>
                    </span>
                  </button>
                ),
              )}
            </div>
          </div>
        ) : null}
      </div>

      {MARKETING_URL ? (
        <p className="mt-6 text-center text-sm">
          Not your school?{" "}
          <a href={`${MARKETING_URL}/login`} className="font-semibold text-accent-1-ink underline">
            Find yours
          </a>
        </p>
      ) : null}
      <p className={MARKETING_URL ? "mt-2 text-center text-sm" : "mt-6 text-center text-sm"}>
        New parent?{" "}
        <Link
          href={codes.length ? `/parents/signup?codes=${codes.join(",")}` : "/parents/signup"}
          className="font-semibold text-accent-1-ink underline">
          Create a parent account
        </Link>
      </p>
      <p className="mt-2 text-center text-sm text-ink/70">
        Platform operators:{" "}
        <a href={PLATFORM_ORIGIN} className="font-semibold text-accent-1-ink underline">
          open platform admin
        </a>
      </p>
      <p className="mt-2 text-center">
        <Link
          href="/"
          className="nb-interactive inline-flex items-center rounded-[var(--radius-nb)] border-[2.5px] border-transparent px-3 py-1.5 text-sm font-semibold text-ink hover:border-ink hover:bg-paper-card hover:shadow-nb-sm"
        >
          ← Portal home
        </Link>
      </p>
    </AuthShell>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <AuthShell>
          <p className="text-center text-ink/70">Loading…</p>
        </AuthShell>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
