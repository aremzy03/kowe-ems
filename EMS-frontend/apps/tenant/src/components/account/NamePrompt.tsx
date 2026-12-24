"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { useMutation } from "@tanstack/react-query";
import { Button, Input, Label } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { needsAnalyticsChoice } from "@/lib/analytics";
import { updateMyProfile } from "@/lib/api/auth";
import { formatApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";

const KEY = "kowe.name-prompt.dismissed";

/**
 * Staff without a name are greeted by their email everywhere. Ask once,
 * after sign-in; "Later" is remembered on this browser (item 10i).
 */
export function NamePrompt() {
  const { profile, applyProfile } = useAuth();
  const pathname = usePathname() ?? "";
  const [open, setOpen] = useState(false);
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");

  const missing = Boolean(profile && !profile.first_name?.trim() && !profile.last_name?.trim());

  useEffect(() => {
    if (!missing || !profile || pathname.startsWith("/profile")) return;
    // One question at a time: the analytics prompt goes first.
    if (needsAnalyticsChoice(profile)) return;
    let dismissed: string[] = [];
    try {
      dismissed = JSON.parse(window.localStorage.getItem(KEY) ?? "[]");
    } catch {
      dismissed = [];
    }
    if (!dismissed.includes(profile.id)) setOpen(true);
  }, [missing, profile, pathname]);

  function later() {
    if (profile) {
      try {
        const dismissed: string[] = JSON.parse(window.localStorage.getItem(KEY) ?? "[]");
        window.localStorage.setItem(KEY, JSON.stringify([...new Set([...dismissed, profile.id])]));
      } catch {
        window.localStorage.setItem(KEY, JSON.stringify([profile.id]));
      }
    }
    setOpen(false);
  }

  const save = useMutation({
    mutationFn: () => updateMyProfile({ first_name: first.trim(), last_name: last.trim() }),
    onSuccess: (next) => {
      applyProfile(next);
      setOpen(false);
    },
  });

  if (!missing) return null;

  return (
    <Modal
      open={open}
      onClose={later}
      title="What should we call you?"
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={later} disabled={save.isPending}>
            Later
          </Button>
          <Button
            size="sm"
            onClick={() => save.mutate()}
            disabled={save.isPending || (!first.trim() && !last.trim())}
          >
            {save.isPending ? "Saving…" : "Save name"}
          </Button>
        </>
      }
    >
      <form
        className="space-y-3 text-sm"
        onSubmit={(e) => {
          e.preventDefault();
          if (first.trim() || last.trim()) save.mutate();
        }}
      >
        <p className="text-ink/75">
          Colleagues and parents see your name on receipts, the finance log and messages instead of{" "}
          <span className="font-mono">{profile?.email}</span>.
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <Label htmlFor="name-prompt-first">First name</Label>
            <Input id="name-prompt-first" value={first} autoComplete="given-name" onChange={(e) => setFirst(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="name-prompt-last">Last name</Label>
            <Input id="name-prompt-last" value={last} autoComplete="family-name" onChange={(e) => setLast(e.target.value)} />
          </div>
        </div>
        {save.isError ? (
          <p role="alert" className="text-danger-ink">{formatApiError(save.error, "Could not save your name")}</p>
        ) : null}
        <button type="submit" className="sr-only">Save name</button>
      </form>
    </Modal>
  );
}
