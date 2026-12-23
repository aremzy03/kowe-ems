"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  Input,
  Label,
  PageHeader,
  Select,
  Textarea,
} from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { formatApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format-date";
import { NG_STATES } from "@/lib/ng-states";
import {
  schoolApi,
  type SchoolImageKind,
  type SchoolProfile,
  type SchoolProfileText,
} from "@/lib/api/school";

const EMPTY: SchoolProfileText = {
  address: "",
  phone: "",
  email: "",
  motto: "",
  principal_name: "",
  principal_title: "Principal",
  state: "",
};

const MAX_BYTES = 1024 * 1024;

function pickText(p: SchoolProfile): SchoolProfileText {
  return {
    address: p.address,
    phone: p.phone,
    email: p.email,
    motto: p.motto,
    principal_name: p.principal_name,
    principal_title: p.principal_title || "Principal",
    state: p.state ?? "",
  };
}

/** Preview, upload, replace and remove one stored image. */
function ImagePanel({
  kind,
  title,
  hint,
  profile,
  onChanged,
}: {
  kind: SchoolImageKind;
  title: string;
  hint: string;
  profile: SchoolProfile;
  onChanged: (next: SchoolProfile, message: string) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const present = kind === "logo" ? profile.has_logo : profile.has_signature;
  const stamp = kind === "logo" ? profile.logo_updated_at : profile.signature_updated_at;

  useEffect(() => {
    if (!present) {
      setPreview(null);
      return;
    }
    let url: string | null = null;
    let cancelled = false;
    schoolApi
      .imageUrl(kind)
      .then((u) => {
        url = u;
        if (!cancelled) setPreview(u);
        else URL.revokeObjectURL(u);
      })
      .catch(() => !cancelled && setPreview(null));
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [kind, present, stamp]);

  const upload = useMutation({
    mutationFn: (file: File) => schoolApi.uploadImage(kind, file),
    onSuccess: (next) => {
      setError(null);
      onChanged(next, `${title} saved.`);
    },
    onError: (err) => setError(formatApiError(err, "Upload failed")),
  });
  const remove = useMutation({
    mutationFn: () => schoolApi.removeImage(kind),
    onSuccess: (next) => {
      setError(null);
      onChanged(next, `${title} removed.`);
    },
    onError: (err) => setError(formatApiError(err, "Could not remove")),
  });
  const busy = upload.isPending || remove.isPending;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardBody className="space-y-3">
        {/* Logos and signatures print on paper, so they preview on paper in both themes. */}
        <div className="flex h-36 items-center justify-center rounded-[var(--radius-nb)] border-[1.5px] border-dashed border-ink/40 bg-cream p-3">
          {preview ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={preview} alt={title} className="max-h-full max-w-full object-contain" />
          ) : (
            <span className="text-sm text-charcoal/70">None uploaded</span>
          )}
        </div>
        <p className="text-xs text-ink/70">{hint} PNG or JPEG, up to 1 MB.</p>
        {stamp ? <p className="text-xs text-ink/70">Updated {formatDateTime(stamp)}</p> : null}
        <input
          ref={inputRef}
          type="file"
          accept="image/png,image/jpeg"
          className="sr-only"
          aria-label={`Choose ${title.toLowerCase()} image`}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            if (!["image/png", "image/jpeg"].includes(file.type)) {
              setError("Choose a PNG or JPEG image.");
              return;
            }
            if (file.size > MAX_BYTES) {
              setError("That image is larger than 1 MB. Save a smaller copy and try again.");
              return;
            }
            upload.mutate(file);
          }}
        />
        {error ? <p className="text-sm text-danger-ink">{error}</p> : null}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" disabled={busy} onClick={() => inputRef.current?.click()}>
            {upload.isPending ? "Uploading…" : present ? "Replace" : "Upload"}
          </Button>
          {present ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => remove.mutate()}>
              {remove.isPending ? "Removing…" : "Remove"}
            </Button>
          ) : null}
        </div>
      </CardBody>
    </Card>
  );
}

export default function AdminSchoolProfilePage() {
  const queryClient = useQueryClient();
  const profile = useQuery({ queryKey: ["school-profile"], queryFn: schoolApi.get });
  const [draft, setDraft] = useState<SchoolProfileText>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [listingError, setListingError] = useState<string | null>(null);
  // The school's own address, as people type it (set after mount: no SSR host).
  const [host, setHost] = useState("");
  useEffect(() => setHost(window.location.host), []);

  useEffect(() => {
    if (profile.data) setDraft(pickText(profile.data));
  }, [profile.data]);

  const save = useMutation({
    mutationFn: () => schoolApi.update(draft),
    onSuccess: (next) => {
      queryClient.setQueryData(["school-profile"], next);
      setError(null);
      setToast("School details saved.");
    },
    onError: (err) => setError(formatApiError(err, "Could not save")),
  });

  const listing = useMutation({
    mutationFn: (listed_by_name: boolean) => schoolApi.update({ listed_by_name }),
    onSuccess: (next) => {
      queryClient.setQueryData(["school-profile"], next);
      setListingError(null);
      setToast(
        next.listed_by_name
          ? "People can now find the school by name on kowe.app."
          : "The school is hidden from name search on kowe.app.",
      );
    },
    onError: (err) => setListingError(formatApiError(err, "Could not save")),
  });

  function onImageChanged(next: SchoolProfile, message: string) {
    queryClient.setQueryData(["school-profile"], next);
    setToast(message);
  }

  function field<K extends keyof SchoolProfileText>(key: K) {
    return {
      value: draft[key],
      onChange: (e: { target: { value: string } }) =>
        setDraft((d) => ({ ...d, [key]: e.target.value })),
    };
  }

  const unchanged =
    profile.data !== undefined &&
    JSON.stringify(pickText(profile.data)) === JSON.stringify(draft);

  if (profile.isLoading) return <p className="text-sm text-ink/70">Loading…</p>;
  if (profile.isError || !profile.data) {
    return (
      <p className="text-sm text-danger-ink">
        {formatApiError(profile.error, "Could not load the school profile")}
      </p>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="School profile"
        description="Printed on report cards and receipts, and shown in emails to parents"
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <Card>
          <CardHeader>
            <CardTitle>{profile.data.school_name}</CardTitle>
          </CardHeader>
          <CardBody>
            <form
              className="space-y-4"
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                save.mutate();
              }}
            >
              <div>
                <Label htmlFor="sp-motto">Motto</Label>
                <Input id="sp-motto" maxLength={200} placeholder="Knowledge and service" {...field("motto")} />
              </div>
              <div>
                <Label htmlFor="sp-address">Address</Label>
                <Textarea id="sp-address" rows={3} placeholder="12 Allen Avenue&#10;Ikeja, Lagos" {...field("address")} />
              </div>
              <div className="sm:w-1/2 sm:pr-2">
                <Label htmlFor="sp-state">State</Label>
                <Select id="sp-state" {...field("state")}>
                  <option value="">Not set</option>
                  {NG_STATES.map((s) => (
                    <option key={s} value={s}>
                      {s === "FCT" ? "FCT (Abuja)" : s}
                    </option>
                  ))}
                </Select>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <Label htmlFor="sp-phone">Phone</Label>
                  <Input id="sp-phone" type="tel" maxLength={40} {...field("phone")} />
                </div>
                <div>
                  <Label htmlFor="sp-email">Email</Label>
                  <Input id="sp-email" type="email" {...field("email")} />
                </div>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <Label htmlFor="sp-principal">Name on the signature line</Label>
                  <Input id="sp-principal" maxLength={150} placeholder="Mrs A. Bello" {...field("principal_name")} />
                </div>
                <div>
                  <Label htmlFor="sp-title">Title</Label>
                  <Input id="sp-title" maxLength={80} placeholder="Principal" {...field("principal_title")} />
                </div>
              </div>
              <p className="text-xs text-ink/70">
                The school name comes from your Kowe account. Contact support to change it.
              </p>
              {error ? <p className="text-sm text-danger-ink">{error}</p> : null}
              <Button type="submit" disabled={save.isPending || unchanged}>
                {save.isPending ? "Saving…" : "Save details"}
              </Button>
            </form>
          </CardBody>
        </Card>

        <Card className="lg:col-start-1">
          <CardHeader>
            <CardTitle>Finding {profile.data.school_name}</CardTitle>
          </CardHeader>
          <CardBody className="space-y-2">
            <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm has-[:disabled]:cursor-wait">
              <input
                type="checkbox"
                className="size-5 accent-accent-1 dark:accent-accent-1-ink"
                checked={profile.data.listed_by_name}
                disabled={listing.isPending}
                aria-describedby="sp-listing-hint"
                onChange={(e) => listing.mutate(e.target.checked)}
              />
              Let people find {profile.data.school_name} by name on kowe.app
            </label>
            <p id="sp-listing-hint" className="text-xs text-ink/70">
              Parents and staff can type the school&apos;s name on kowe.app/login and pick it from a
              list, with its state. When off, they need the address
              {host ? (
                <>
                  : <span className="font-mono">{host}</span>
                </>
              ) : null}
              .
            </p>
            {listingError ? (
              <p role="alert" className="text-sm text-danger-ink">
                {listingError}
              </p>
            ) : null}
          </CardBody>
        </Card>

        <div className="space-y-6 lg:col-start-2 lg:row-span-2 lg:row-start-1">
          <ImagePanel
            kind="logo"
            title="Logo"
            hint="Your crest, shown at the top of report cards and receipts. A square image works best."
            profile={profile.data}
            onChanged={onImageChanged}
          />
          <ImagePanel
            kind="signature"
            title="Signature"
            hint="Printed above the name on report cards. Sign on white paper and photograph it, or use a scan."
            profile={profile.data}
            onChanged={onImageChanged}
          />
        </div>
      </div>

      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
