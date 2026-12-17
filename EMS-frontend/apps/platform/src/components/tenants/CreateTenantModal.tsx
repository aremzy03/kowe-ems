"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button, Input, Label, Select } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { ApiRequestError } from "@/lib/api/client";
import { mapDrfErrors } from "@/lib/api/errors";
import { createTenant, type CreateTenantInput, type PlatformTenant } from "@/lib/api/platform";
import { NG_STATES } from "@/lib/ng-states";

/** Lowercase, hyphenated web address suggested from the school name. */
function suggestSlug(name: string): string {
  return name
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/&/g, " and ")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .replace(/^[^a-z]+/, "")
    .slice(0, 40)
    .replace(/-+$/, "");
}

type Props = {
  open: boolean;
  rootDomain: string;
  onClose: () => void;
  onCreated: (tenant: PlatformTenant & { invite_sent: boolean }) => void;
};

const EMPTY: CreateTenantInput = { school_name: "", slug: "", admin_email: "", state: "" };

export function CreateTenantModal({ open, rootDomain, onClose, onCreated }: Props) {
  const [values, setValues] = useState<CreateTenantInput>(EMPTY);
  const [slugEdited, setSlugEdited] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: (input: CreateTenantInput) => createTenant(input),
    onSuccess: (tenant) => {
      reset();
      onCreated(tenant);
    },
    onError: (err) => {
      if (err instanceof ApiRequestError) {
        const mapped = mapDrfErrors(err.data);
        setErrors(mapped.fields);
        setFormError(mapped.form ?? (Object.keys(mapped.fields).length ? null : err.message));
      } else {
        setFormError(err instanceof Error ? err.message : "Could not create the school");
      }
    },
  });

  function reset() {
    setValues(EMPTY);
    setSlugEdited(false);
    setErrors({});
    setFormError(null);
  }

  function close() {
    if (create.isPending) return;
    reset();
    onClose();
  }

  function setName(name: string) {
    setValues((v) => ({ ...v, school_name: name, slug: slugEdited ? v.slug : suggestSlug(name) }));
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setErrors({});
    setFormError(null);
    create.mutate({
      school_name: values.school_name.trim(),
      slug: values.slug.trim().toLowerCase(),
      admin_email: values.admin_email.trim(),
      state: values.state ?? "",
    });
  }

  const ready = values.school_name.trim() && values.slug.trim() && values.admin_email.trim();

  return (
    <Modal
      open={open}
      onClose={close}
      title="New school"
      footer={
        <>
          <Button variant="secondary" onClick={close} disabled={create.isPending}>
            Cancel
          </Button>
          <Button type="submit" form="create-tenant" disabled={!ready || create.isPending}>
            {create.isPending ? "Creating…" : "Create school"}
          </Button>
        </>
      }
    >
      <form id="create-tenant" onSubmit={submit} className="space-y-4 text-sm">
        <div className="space-y-1.5">
          <Label htmlFor="ct-name">School name</Label>
          <Input
            id="ct-name"
            value={values.school_name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Greenfield College"
            autoComplete="off"
          />
          {errors.school_name ? <p className="text-danger-ink">{errors.school_name}</p> : null}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="ct-slug">Web address</Label>
          <div className="flex items-stretch overflow-hidden rounded-[var(--radius-nb-sm)] border border-ink bg-paper-field focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-[3px] focus-within:outline-accent-1-ink">
            <input
              id="ct-slug"
              value={values.slug}
              onChange={(e) => {
                setSlugEdited(true);
                setValues((v) => ({ ...v, slug: e.target.value.toLowerCase() }));
              }}
              className="min-w-0 flex-1 bg-transparent px-3 py-2 text-ink outline-none"
              style={{ fontFamily: "var(--font-mono)" }}
              autoComplete="off"
              spellCheck={false}
              placeholder="greenfield"
            />
            <span
              className="flex shrink-0 items-center border-l border-ink/30 bg-paper-tint px-3 text-ink/70"
              style={{ fontFamily: "var(--font-mono)" }}
            >
              .{rootDomain}
            </span>
          </div>
          {errors.slug ? (
            <p className="text-danger-ink">{errors.slug}</p>
          ) : (
            <p className="text-xs text-ink/65">
              Lowercase letters, digits and hyphens. This can&apos;t be changed later.
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="ct-state">State (optional)</Label>
          <Select
            id="ct-state"
            value={values.state ?? ""}
            onChange={(e) => setValues((v) => ({ ...v, state: e.target.value }))}
          >
            <option value="">Not set</option>
            {NG_STATES.map((s) => (
              <option key={s} value={s}>
                {s === "FCT" ? "FCT (Abuja)" : s}
              </option>
            ))}
          </Select>
          {errors.state ? (
            <p className="text-danger-ink">{errors.state}</p>
          ) : (
            <p className="text-xs text-ink/65">
              Shown next to the name when parents search for the school on kowe.app.
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="ct-email">First admin&apos;s email</Label>
          <Input
            id="ct-email"
            type="email"
            value={values.admin_email}
            onChange={(e) => setValues((v) => ({ ...v, admin_email: e.target.value }))}
            placeholder="head@greenfield.edu.ng"
            autoComplete="off"
          />
          {errors.admin_email ? (
            <p className="text-danger-ink">{errors.admin_email}</p>
          ) : (
            <p className="text-xs text-ink/65">
              They get an email invite to set their own password and finish setting up the
              school.
            </p>
          )}
        </div>

        {create.isPending ? (
          <p className="text-ink/70">Setting up the school&apos;s database. This takes a few seconds…</p>
        ) : null}
        {formError ? <p className="font-medium text-danger-ink">{formError}</p> : null}
      </form>
    </Modal>
  );
}
