"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AnalyticsPreferenceCard } from "@/components/account/AnalyticsPreferenceCard";
import { AppearanceCard } from "@/components/account/AppearanceCard";
import { ChangePasswordCard } from "@/components/account/ChangePasswordCard";
import { DeleteAccountCard } from "@/components/account/DeleteAccountCard";
import { Button, Card, CardBody, CardHeader, CardTitle, Input, Label, PageHeader } from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { academicsApi, type MyContact } from "@/lib/api/academics";
import { updateMyProfile } from "@/lib/api/auth";
import { ApiRequestError } from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";

/**
 * The parent's own account (item 12g): name, WhatsApp number, which
 * messages they get, and their password.
 */
export default function ParentAccountPage() {
  const qc = useQueryClient();
  const { profile, applyProfile } = useAuth();
  const [name, setName] = useState({ first_name: "", last_name: "" });
  const [phone, setPhone] = useState("");
  const [toast, setToast] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [contactError, setContactError] = useState<string | null>(null);

  const contact = useQuery({
    queryKey: ["academics", "my-contact"],
    queryFn: () => academicsApi.myContact(),
  });

  useEffect(() => {
    if (profile) setName({ first_name: profile.first_name ?? "", last_name: profile.last_name ?? "" });
  }, [profile]);
  useEffect(() => {
    if (contact.data) setPhone(contact.data.phone_number);
  }, [contact.data]);

  const saveName = useMutation({
    mutationFn: () => updateMyProfile({ first_name: name.first_name.trim(), last_name: name.last_name.trim() }),
    onSuccess: (next) => {
      applyProfile(next);
      setNameError(null);
      setToast("Name saved.");
    },
    onError: (err) => setNameError(formatApiError(err, "Could not save your name")),
  });

  const saveContact = useMutation({
    mutationFn: (body: Partial<MyContact>) => academicsApi.updateMyContact(body),
    // Tick the box straight away; put it back if the save fails.
    onMutate: (body) => {
      const previous = qc.getQueryData<MyContact>(["academics", "my-contact"]);
      if (previous && !("phone_number" in body)) {
        qc.setQueryData(["academics", "my-contact"], { ...previous, ...body });
      }
      return { previous };
    },
    onError: (err, _body, context) => {
      if (context?.previous) qc.setQueryData(["academics", "my-contact"], context.previous);
      // Show the field's own message, without the "phone_number:" prefix.
      const field = err instanceof ApiRequestError ? (err.data as { phone_number?: unknown })?.phone_number : null;
      setContactError(Array.isArray(field) && typeof field[0] === "string" ? field[0] : formatApiError(err, "Could not save"));
    },
    onSuccess: (next, body) => {
      qc.setQueryData(["academics", "my-contact"], next);
      setContactError(null);
      setToast("phone_number" in body ? "Phone number saved." : "Message settings saved.");
    },
  });

  const nameUnchanged =
    name.first_name.trim() === (profile?.first_name ?? "") && name.last_name.trim() === (profile?.last_name ?? "");
  const data = contact.data;

  return (
    <div className="mx-auto w-full max-w-xl space-y-6">
      <PageHeader title="Your account" description={profile?.email} />

      <Card>
        <CardHeader>
          <CardTitle as="h2">Name</CardTitle>
        </CardHeader>
        <CardBody>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              saveName.mutate();
            }}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <Label htmlFor="acct-first">First name</Label>
                <Input
                  id="acct-first"
                  autoComplete="given-name"
                  value={name.first_name}
                  onChange={(e) => setName((n) => ({ ...n, first_name: e.target.value }))}
                />
              </div>
              <div>
                <Label htmlFor="acct-last">Last name</Label>
                <Input
                  id="acct-last"
                  autoComplete="family-name"
                  value={name.last_name}
                  onChange={(e) => setName((n) => ({ ...n, last_name: e.target.value }))}
                />
              </div>
            </div>
            {nameError ? <p role="alert" className="text-sm text-danger-ink">{nameError}</p> : null}
            <Button
              type="submit"
              size="sm"
              disabled={!profile || saveName.isPending || nameUnchanged || !(name.first_name.trim() || name.last_name.trim())}
            >
              {saveName.isPending ? "Saving…" : "Save name"}
            </Button>
          </form>
        </CardBody>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle as="h2">Phone and messages</CardTitle>
        </CardHeader>
        <CardBody className="space-y-4">
          {contact.isLoading ? (
            <p className="text-sm text-ink/70">Loading…</p>
          ) : contact.isError ? (
            <p role="alert" className="text-sm text-danger-ink">
              {formatApiError(contact.error, "Could not load your details")}
            </p>
          ) : data ? (
            <>
              <form
                className="space-y-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  saveContact.mutate({ phone_number: phone.trim() });
                }}
              >
                <Label htmlFor="acct-phone">WhatsApp number</Label>
                <div className="flex flex-wrap gap-2">
                  <Input
                    id="acct-phone"
                    type="tel"
                    autoComplete="tel"
                    className="font-mono max-w-xs"
                    placeholder="0803 123 4567"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                  />
                  <Button
                    type="submit"
                    size="sm"
                    variant="secondary"
                    disabled={saveContact.isPending || phone.trim() === data.phone_number}
                  >
                    Save number
                  </Button>
                </div>
                <p className="text-xs text-ink/70">The school also uses this number to reach you.</p>
              </form>

              <fieldset className="space-y-2">
                <legend className="text-sm font-medium">Send me fee, result and school messages by</legend>
                <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm has-[:disabled]:cursor-wait">
                  <input
                    type="checkbox"
                    className="size-5 accent-accent-1 dark:accent-accent-1-ink"
                    checked={data.notify_email}
                    disabled={saveContact.isPending}
                    onChange={(e) => saveContact.mutate({ notify_email: e.target.checked })}
                  />
                  Email ({profile?.email})
                </label>
                <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm has-[:disabled]:cursor-wait">
                  <input
                    type="checkbox"
                    className="size-5 accent-accent-1 dark:accent-accent-1-ink"
                    checked={data.notify_whatsapp}
                    disabled={saveContact.isPending}
                    onChange={(e) => saveContact.mutate({ notify_whatsapp: e.target.checked })}
                  />
                  WhatsApp{data.phone_number ? "" : " (add a number above)"}
                </label>
                {!data.notify_email && !data.notify_whatsapp ? (
                  <p className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-3 py-2 text-sm">
                    You won&apos;t get any messages from the school. You can still see everything here.
                  </p>
                ) : null}
              </fieldset>
              {contactError ? (
                <p role="alert" id="contact-error" className="text-sm text-danger-ink">
                  {contactError}
                </p>
              ) : null}
            </>
          ) : null}
        </CardBody>
      </Card>

      <ChangePasswordCard />
      <AppearanceCard />
      <AnalyticsPreferenceCard />
      <DeleteAccountCard />
      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </div>
  );
}
