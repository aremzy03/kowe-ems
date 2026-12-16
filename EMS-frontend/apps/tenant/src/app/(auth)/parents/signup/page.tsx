"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { AuthShell } from "@/components/layout/AuthShell";
import { Button, Input, Label } from "@/components/ui";
import { parentSignup } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors, formatApiError } from "@/lib/api/errors";
import { formatCode, parseCodes } from "@/lib/parent/linking-codes";

const schema = z.object({
  first_name: z.string().min(1, "First name is required"),
  last_name: z.string().min(1, "Last name is required"),
  email: z.string().email("Enter a valid email"),
});

type FormValues = z.infer<typeof schema>;

function ParentSignupForm() {
  // Codes from an invite link or a scanned slip (?codes=A,B).
  const codes = parseCodes(useSearchParams().get("codes"));
  const many = codes.length > 1;
  const loginHref = codes.length ? `/login?codes=${codes.join(",")}` : "/login";
  const [formError, setFormError] = useState<string | null>(null);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      first_name: "",
      last_name: "",
      email: "",
    },
  });

  async function onSubmit(values: FormValues) {
    setFormError(null);
    try {
      await parentSignup(codes.length ? { ...values, codes } : values);
      setSentTo(values.email);
    } catch (err) {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        for (const [k, v] of Object.entries(mapped.fields)) {
          if (k in values) setError(k as keyof FormValues, { message: v });
        }
        setFormError(mapped.form ?? formatApiError(err, "Could not create your account"));
      } else {
        setFormError(formatApiError(err, "Could not create your account"));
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
          Parent signup
        </h1>
        {sentTo ? (
          <div className="mt-6 space-y-3">
            <p className="text-ink/80">
              Check <span className="font-semibold">{sentTo}</span> for a link to
              finish creating your account. The link works for 24 hours.
              {codes.length
                ? ` When you open it, we'll link ${many ? "your children" : "your child"} too.`
                : null}
            </p>
            <p className="text-sm text-ink/70">
              Nothing arrived? Check spam, or{" "}
              <button
                type="button"
                className="font-semibold text-accent-1 underline"
                onClick={() => setSentTo(null)}
              >
                try again
              </button>
              .
            </p>
          </div>
        ) : (
        <>
        {codes.length ? (
          <div className="mt-3 space-y-2">
            <p className="text-ink/75">
              Your school sent you {many ? `${codes.length} linking codes` : "a linking code"}.
              Create your account and we&apos;ll link {many ? "your children" : "your child"} for you.
            </p>
            <ul className="flex flex-wrap gap-2" aria-label="Linking codes">
              {codes.map((code) => (
                <li
                  key={code}
                  className="rounded-[var(--radius-nb)] border-2 border-ink bg-paper px-2 py-0.5 text-sm"
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  {formatCode(code)}
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="mt-2 text-ink/75">
            We&apos;ll email you a link to confirm your address and choose a
            password. Then link your child with the school&apos;s linking code.
          </p>
        )}

        <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-4">
          <div>
            <Label htmlFor="first_name">First name</Label>
            <Input id="first_name" autoComplete="given-name" {...register("first_name")} />
            {errors.first_name ? (
              <p className="mt-1 text-sm text-danger-ink">{errors.first_name.message}</p>
            ) : null}
          </div>
          <div>
            <Label htmlFor="last_name">Last name</Label>
            <Input id="last_name" autoComplete="family-name" {...register("last_name")} />
            {errors.last_name ? (
              <p className="mt-1 text-sm text-danger-ink">{errors.last_name.message}</p>
            ) : null}
          </div>
          <div>
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" autoComplete="email" {...register("email")} />
            {errors.email ? (
              <p className="mt-1 text-sm text-danger-ink">{errors.email.message}</p>
            ) : null}
          </div>
          {formError ? (
            <p role="alert" className="text-sm font-medium text-danger-ink">{formError}</p>
          ) : null}
          <Button type="submit" className="w-full" size="lg" disabled={isSubmitting}>
            {isSubmitting ? "Sending…" : "Email me a link"}
          </Button>
          {/* Analytics notice (playbook Prompt 8, D2). There is no privacy
              page on kowe.app yet; link it here once there is. */}
          <p className="text-xs text-ink/70">
            Kowe records how the app is used, including your email so we can follow up on a problem. Student
            details stay hidden. You can turn this off in Account.
          </p>
        </form>
        </>
        )}

        <p className="mt-5 text-center text-sm text-ink/70">
          Already have an account?{" "}
          <Link href={loginHref} className="font-semibold text-accent-1 underline">
            Sign in
          </Link>
        </p>
      </div>
    </AuthShell>
  );
}

export default function ParentSignupPage() {
  return (
    <Suspense
      fallback={
        <AuthShell>
          <p className="text-center text-ink/70">Loading…</p>
        </AuthShell>
      }
    >
      <ParentSignupForm />
    </Suspense>
  );
}
