"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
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
  me,
  navigateAfterAuth,
  NOT_A_SCHOOL_ACCOUNT,
  refresh,
} from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import { track } from "@/lib/analytics";
import { MARKETING_URL } from "@/lib/api/config";
import { lookupSchoolName } from "@/lib/api/school";
import { getTenantSlug } from "@/lib/api/tenant";
import { useAuth } from "@/lib/auth/auth-provider";
import { clearSchoolSession, hasSessionHint, isSchoolRole, setAccessToken } from "@/lib/auth/token-store";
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
  const { accessToken, role, ready, setSession } = useAuth();
  // True while asking the API whether this browser is still signed in.
  const [checking, setChecking] = useState(false);
  // Linking codes from a parent invite link; the parent home links them.
  const codes = parseCodes(searchParams.get("codes"));
  const [formError, setFormError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);

  // Already signed in: go to your dashboard (or ?next=) instead of signing in again.
  // The auth provider never restores a session on sign-in pages, so ask here,
  // but only in a browser that has signed in before (the session hint).
  useEffect(() => {
    if (!ready || useMocks) return;
    const next = searchParams.get("next");
    const go = (signedInRole: NonNullable<typeof role>) => {
      if (signedInRole === "parent") savePendingCodes(codes);
      navigateAfterAuth(signedInRole, router, next);
    };
    if (accessToken && role) {
      go(role);
      return;
    }
    if (!hasSessionHint()) return;
    let live = true;
    setChecking(true);
    (async () => {
      const refreshed = await refresh();
      if (!live) return;
      if (refreshed?.access) {
        setAccessToken(refreshed.access);
        try {
          const profile = await me();
          if (!live) return;
          if (isSchoolRole(profile.role)) {
            setSession(refreshed.access, profile.role, profile);
            go(profile.role);
            return;
          }
        } catch {
          /* fall through to the form */
        }
      }
      // No live session: forget the hint so later visits don't ask again.
      clearSchoolSession();
      if (live) setChecking(false);
    })();
    return () => {
      live = false;
    };
    // Once, when the provider has finished restoring.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);
  // This school's name, from its address; the heading reads generic until it arrives.
  const [schoolName, setSchoolName] = useState<string | null>(null);
  useEffect(() => {
    const slug = getTenantSlug();
    if (!slug) return;
    let live = true;
    lookupSchoolName(slug)
      .then((name) => {
        if (live) setSchoolName(name);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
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
      // A platform account (only possible off a school host) never gets a
      // session here, and the school app never sends anyone to the platform app.
      if (data.role && !isSchoolRole(data.role)) {
        clearSchoolSession();
        setFormError(NOT_A_SCHOOL_ACCOUNT);
        return;
      }
      if (data.requires_2fa && data.pre_auth_token) {
        applyPreAuthChallenge(data);
        if (data.enrollment_required) {
          router.push("/2fa/setup");
        } else {
          router.push("/2fa/verify");
        }
        return;
      }
      if (data.access && isSchoolRole(data.role)) {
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
          {schoolName ? `Sign in to ${schoolName}` : "Sign in to your school"}
        </h1>
        <p className="mt-2 text-ink/75">Use the email and password you have for this school on Kowe.</p>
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
        {checking ? (
          <p role="status" className="py-6 text-center font-medium text-ink/80">
            Checking whether you&apos;re already signed in…
          </p>
        ) : (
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
              <div className="relative">
                <Input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  className="pr-[4.5rem]"
                  {...register("password")}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-pressed={showPassword}
                  aria-controls="password"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded-[var(--radius-nb-sm)] px-2.5 py-1 text-sm font-semibold text-accent-1-ink underline underline-offset-2 hover:bg-paper-tint focus-visible:outline focus-visible:outline-[3px] focus-visible:outline-offset-1 focus-visible:outline-accent-1-ink"
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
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
        )}

        {useMocks ? (
          <div className="mt-6 border-t-[2.5px] border-ink pt-5">
            <h2
              className="mb-3 text-lg font-bold"
              style={{ fontFamily: "var(--font-heading)" }}
            >
              Quick pick (dev mocks)
            </h2>
            <div className="flex flex-col gap-2">
              {LOGIN_ROLE_OPTIONS.map(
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
