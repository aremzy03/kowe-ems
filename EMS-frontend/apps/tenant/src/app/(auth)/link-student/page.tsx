"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AuthShell } from "@/components/layout/AuthShell";
import {
  Button,
  buttonClass,
  Input,
  Label,
} from "@/components/ui";
import { apiFetch, ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors, formatApiError } from "@/lib/api/errors";
import { formatCode, normalizeCode } from "@/lib/parent/linking-codes";

type RedeemResponse = {
  detail?: string;
  student_id?: string;
  student_name?: string;
  code?: string;
};

function LinkStudentForm() {
  const queryClient = useQueryClient();
  // ?code= from a scanned slip or an invite link.
  const fromLink = normalizeCode(useSearchParams().get("code") ?? "");
  const [code, setCode] = useState(fromLink ? formatCode(fromLink) : "");
  const [error, setError] = useState<string | null>(null);
  const [linkedName, setLinkedName] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    const normalized = normalizeCode(code);
    if (!normalized) {
      setError("Enter the 8-character linking code from your school, like ABCD-EFGH.");
      return;
    }
    setBusy(true);
    try {
      const data = await apiFetch<RedeemResponse>(
        "/api/academics/linking-codes/redeem/",
        {
          method: "POST",
          body: {
            code: normalized,
            relationship_to_student: "guardian",
          },
          auth: true,
          scope: "tenant",
        },
      );
      setLinkedName(data.student_name || "your child");
      await queryClient.invalidateQueries({ queryKey: ["academics", "my-students"] });
    } catch (err) {
      if (err instanceof ApiRequestError) {
        setError(mapDrfErrors(err.data).form ?? formatApiError(err, "Could not link the student"));
      } else {
        setError(formatApiError(err, "Could not link the student"));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell>
      <div className="rounded-[var(--radius-nb-lg)] border-[3.5px] border-ink bg-paper-card p-6 shadow-nb-lg sm:p-8">
        <p
          className="mb-1 text-sm text-accent-1"
          style={{ fontFamily: "var(--font-accent)" }}
        >
          Parent
        </p>
        <h1
          className="text-3xl font-bold"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          Link student
        </h1>
        <p className="mt-2 text-ink/75">
          Enter the school-issued linking code to connect your child to this
          parent account.
        </p>

        {linkedName ? (
          <div className="mt-6 space-y-4">
            <div className="rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-success/15 px-4 py-3 shadow-nb-sm">
              <p className="font-semibold text-ink">Linked {linkedName}.</p>
              <p className="mt-1 text-sm text-ink/70">
                Fees, results and attendance now show on your parent home.
              </p>
            </div>
            <Link href="/parent" className={buttonClass({ size: "lg", className: "w-full" })}>
              Go to parent home
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <div>
              <Label htmlFor="linking-code">Linking code</Label>
              <Input
                id="linking-code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                autoComplete="off"
                autoCapitalize="characters"
                placeholder="ABCD-EFGH"
                style={{ fontFamily: "var(--font-mono)" }}
              />
            </div>
            {error ? (
              <p role="alert" className="text-sm font-medium text-danger-ink">{error}</p>
            ) : null}
            <Button type="submit" className="w-full" size="lg" disabled={busy}>
              {busy ? "Linking…" : "Link student"}
            </Button>
          </form>
        )}

        <p className="mt-4">
          <Link href="/parent" className="text-sm font-semibold text-ink underline">
            Back to parent portal
          </Link>
        </p>
      </div>
    </AuthShell>
  );
}

export default function LinkStudentPage() {
  return (
    <Suspense
      fallback={
        <AuthShell>
          <p className="text-center text-ink/70">Loading…</p>
        </AuthShell>
      }
    >
      <LinkStudentForm />
    </Suspense>
  );
}
