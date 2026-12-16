"use client";

import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button, Card, CardBody, Input, Label, PageHeader } from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { AnalyticsPreferenceCard } from "@/components/account/AnalyticsPreferenceCard";
import { AppearanceCard } from "@/components/account/AppearanceCard";
import { ChangePasswordCard } from "@/components/account/ChangePasswordCard";
import { TwoFactorCard } from "@/components/account/TwoFactorCard";
import { updateMyProfile } from "@/lib/api/auth";
import { formatApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";

export default function ProfilePage() {
  const { profile, applyProfile } = useAuth();
  const [draft, setDraft] = useState({ first_name: "", last_name: "" });
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (profile) {
      setDraft({ first_name: profile.first_name ?? "", last_name: profile.last_name ?? "" });
    }
  }, [profile]);

  const save = useMutation({
    mutationFn: () =>
      updateMyProfile({
        first_name: draft.first_name.trim(),
        last_name: draft.last_name.trim(),
      }),
    onSuccess: (next) => {
      applyProfile(next);
      setError(null);
      setSaved(true);
    },
    onError: (err) => setError(formatApiError(err, "Could not save your name")),
  });

  const unchanged =
    draft.first_name.trim() === (profile?.first_name ?? "") &&
    draft.last_name.trim() === (profile?.last_name ?? "");
  const missingName = profile && !profile.first_name && !profile.last_name;

  return (
    <div className="max-w-xl space-y-6">
      <PageHeader title="Profile" description={profile?.email} />

      {missingName ? (
        <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-info px-3 py-2 text-sm">
          Add your name so colleagues and parents see it instead of your email address.
        </p>
      ) : null}

      <Card>
        <CardBody>
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <Label htmlFor="me-first">First name</Label>
                <Input
                  id="me-first"
                  autoComplete="given-name"
                  value={draft.first_name}
                  onChange={(e) => setDraft((d) => ({ ...d, first_name: e.target.value }))}
                />
              </div>
              <div>
                <Label htmlFor="me-last">Last name</Label>
                <Input
                  id="me-last"
                  autoComplete="family-name"
                  value={draft.last_name}
                  onChange={(e) => setDraft((d) => ({ ...d, last_name: e.target.value }))}
                />
              </div>
            </div>
            <p className="text-xs text-ink/70">
              Your name is shared by every school you belong to on Kowe.
            </p>
            {error ? <p className="text-sm text-danger-ink">{error}</p> : null}
            <Button
              type="submit"
              disabled={!profile || save.isPending || unchanged || !(draft.first_name.trim() || draft.last_name.trim())}
            >
              {save.isPending ? "Saving…" : "Save name"}
            </Button>
          </form>
        </CardBody>
      </Card>

      <ChangePasswordCard />
      <TwoFactorCard />
      <AppearanceCard />
      <AnalyticsPreferenceCard />

      <Toast open={saved} message="Name saved." onClose={() => setSaved(false)} />
    </div>
  );
}
