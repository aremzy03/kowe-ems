"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent } from "react";
import { Badge, Button, EditButton, Input, Label, Select } from "@/components/ui";
import { ConfirmDeleteModal, CopyButton, Modal, SearchPicker } from "@/components/ui/client";
import {
  academicsApi,
  type Guardian,
  type GuardianRelationship,
  type Student,
  type StudentGuardianLinkNested,
} from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";

export const GUARDIANS_DRAWER_ID = "guardians-drawer";

export const RELATIONSHIPS: { value: GuardianRelationship; label: string }[] = [
  { value: "mother", label: "Mother" },
  { value: "father", label: "Father" },
  { value: "guardian", label: "Guardian" },
];

function relationshipLabel(value?: string) {
  return RELATIONSHIPS.find((r) => r.value === value)?.label ?? value ?? "Guardian";
}

function guardianLabel(g: Pick<Guardian, "full_name" | "phone_number" | "user_email">) {
  return g.full_name || g.phone_number || g.user_email || "Guardian";
}

function linkLabel(link: StudentGuardianLinkNested) {
  return link.guardian_full_name || link.guardian_phone_number || link.guardian_email || "this guardian";
}

const MONO = { fontFamily: "var(--font-mono)" } as const;

function SectionTitle({ id, children }: { id: string; children: string }) {
  return (
    <h3 id={id} className="text-sm font-bold" style={{ fontFamily: "var(--font-heading)" }}>
      {children}
    </h3>
  );
}

/**
 * Guardians for one student, in a drawer opened from the row's Guardians
 * button: linking code, linked guardians, add or link another.
 */
export function StudentGuardiansDrawer({
  student,
  name,
  onClose,
  onCopyCode,
  copied,
  onReissue,
  reissuing,
  reissueError,
  onNotify,
}: {
  student: Student | null;
  name: string;
  onClose: () => void;
  onCopyCode: (code: string) => void;
  copied: boolean;
  /** Asks the page to reissue (it confirms first when a code is live). */
  onReissue: (student: Student, code: string | null) => void;
  reissuing: boolean;
  reissueError: string | null;
  onNotify: (message: string) => void;
}) {
  const title = student
    ? `Guardians — ${name || "Student"}${student.admission_number ? ` · ${student.admission_number}` : ""}`
    : "Guardians";
  return (
    <Modal open={Boolean(student)} onClose={onClose} title={title} variant="drawer" id={GUARDIANS_DRAWER_ID}>
      {student ? (
        <DrawerBody
          key={student.id}
          student={student}
          name={name}
          onCopyCode={onCopyCode}
          copied={copied}
          onReissue={onReissue}
          reissuing={reissuing}
          reissueError={reissueError}
          onNotify={onNotify}
        />
      ) : null}
    </Modal>
  );
}

function DrawerBody({
  student,
  name,
  onCopyCode,
  copied,
  onReissue,
  reissuing,
  reissueError,
  onNotify,
}: {
  student: Student;
  name: string;
  onCopyCode: (code: string) => void;
  copied: boolean;
  onReissue: (student: Student, code: string | null) => void;
  reissuing: boolean;
  reissueError: string | null;
  onNotify: (message: string) => void;
}) {
  const studentId = student.id;
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newRel, setNewRel] = useState<GuardianRelationship>("guardian");
  const [newPrimary, setNewPrimary] = useState(false);
  const [existingId, setExistingId] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [editRel, setEditRel] = useState<GuardianRelationship>("guardian");
  const [pendingUnlink, setPendingUnlink] = useState<StudentGuardianLinkNested | null>(null);
  const [unlinkError, setUnlinkError] = useState<string | null>(null);

  const detail = useQuery({
    queryKey: ["academics", "student", studentId],
    queryFn: () => academicsApi.students.get(studentId),
  });
  const guardians = useQuery({
    queryKey: ["academics", "guardians"],
    queryFn: () => academicsApi.guardians.list(),
  });

  const links = useMemo(() => detail.data?.guardian_links ?? [], [detail.data]);
  const linkedGuardianIds = useMemo(() => new Set(links.map((link) => link.guardian)), [links]);
  const unlinkedGuardians = (guardians.data ?? []).filter((g) => !linkedGuardianIds.has(g.id));

  function invalidate() {
    void qc.invalidateQueries({ queryKey: ["academics", "student", studentId] });
    void qc.invalidateQueries({ queryKey: ["academics", "students"] });
    void qc.invalidateQueries({ queryKey: ["academics", "guardians"] });
    void qc.invalidateQueries({ queryKey: ["academics", "guardian-links"] });
  }

  const addNew = useMutation({
    mutationFn: async () => {
      const guardian = await academicsApi.guardians.create({
        full_name: newName.trim(),
        phone_number: newPhone.trim(),
        email: newEmail.trim(),
        relationship_to_student: newRel,
      });
      return academicsApi.guardianLinks.create({
        student: studentId,
        guardian: guardian.id,
        is_primary_contact: newPrimary || links.length === 0,
      });
    },
    onSuccess: () => {
      const added = newName.trim() || newPhone.trim() || newEmail.trim();
      setNewName("");
      setNewPhone("");
      setNewEmail("");
      setNewRel("guardian");
      setNewPrimary(false);
      setError(null);
      invalidate();
      onNotify(`${added} added as a guardian of ${name || "this student"}.`);
    },
    onError: (err) => setError(formatApiError(err, "Could not add the guardian")),
  });

  const linkExisting = useMutation({
    mutationFn: () =>
      academicsApi.guardianLinks.create({
        student: studentId,
        guardian: existingId,
        is_primary_contact: links.length === 0,
      }),
    onSuccess: () => {
      const g = (guardians.data ?? []).find((x) => x.id === existingId);
      setExistingId("");
      setError(null);
      invalidate();
      onNotify(`${g ? guardianLabel(g) : "Guardian"} linked to ${name || "this student"}.`);
    },
    onError: (err) => setError(formatApiError(err, "Could not link the guardian")),
  });

  const unlink = useMutation({
    mutationFn: (link: StudentGuardianLinkNested) => academicsApi.guardianLinks.remove(link.id),
    onSuccess: (_data, link) => {
      setPendingUnlink(null);
      setUnlinkError(null);
      setError(null);
      invalidate();
      onNotify(`${linkLabel(link)} unlinked from ${name || "this student"}.`);
    },
    onError: (err) => setUnlinkError(formatApiError(err, "Could not unlink the guardian")),
  });

  const setPrimary = useMutation({
    mutationFn: (link: StudentGuardianLinkNested) =>
      academicsApi.guardianLinks.update(link.id, { is_primary_contact: true }),
    onSuccess: (_data, link) => {
      setError(null);
      invalidate();
      onNotify(`${linkLabel(link)} is now the primary contact.`);
    },
    onError: (err) => setError(formatApiError(err, "Could not set the primary contact")),
  });

  const saveEdit = useMutation({
    mutationFn: (guardianId: string) =>
      academicsApi.guardians.update(guardianId, {
        full_name: editName.trim(),
        phone_number: editPhone.trim(),
        email: editEmail.trim(),
        relationship_to_student: editRel,
      }),
    onSuccess: () => {
      setEditingId(null);
      setError(null);
      invalidate();
      onNotify("Guardian details saved.");
    },
    onError: (err) => setError(formatApiError(err, "Could not save the guardian")),
  });

  function startEdit(link: StudentGuardianLinkNested) {
    const match = (guardians.data ?? []).find((g) => g.id === link.guardian);
    setEditingId(link.guardian);
    setEditName(match?.full_name || link.guardian_full_name || "");
    setEditPhone(match?.phone_number || link.guardian_phone_number || "");
    setEditEmail(match?.email || link.guardian_email || "");
    setEditRel((match?.relationship_to_student || link.relationship_to_student || "guardian") as GuardianRelationship);
  }

  const code = detail.data ? detail.data.linking_code ?? null : student.linking_code ?? null;
  const busy =
    addNew.isPending || linkExisting.isPending || unlink.isPending || setPrimary.isPending || saveEdit.isPending;
  const canAdd = Boolean(newName.trim() || newPhone.trim() || newEmail.trim());

  function submitNew(e: FormEvent) {
    e.preventDefault();
    if (canAdd && !addNew.isPending) addNew.mutate();
  }

  return (
    <div className="space-y-6">
      <section className="space-y-2" aria-labelledby="gd-code">
        <SectionTitle id="gd-code">Linking code</SectionTitle>
        <div className="flex flex-wrap items-center gap-3">
          {code ? (
            <>
              <span className="text-lg tracking-wide" style={MONO}>
                {code}
              </span>
              <CopyButton label={`linking code ${code}`} copied={copied} onCopy={() => onCopyCode(code)} />
            </>
          ) : (
            <span className="text-sm text-ink/75">No unused code. Issue a new one for the parent.</span>
          )}
          <Button
            variant={code ? "ghost" : "primary"}
            size="sm"
            disabled={reissuing || detail.isLoading}
            onClick={() => onReissue(student, code)}
          >
            {reissuing ? "Issuing…" : code ? "Reissue code" : "Issue new code"}
          </Button>
        </div>
        <p className="text-xs text-ink/70">
          The parent enters it at <span style={MONO}>/link-student</span> after signing up.
        </p>
        {reissueError ? (
          <p role="alert" className="text-sm text-danger-ink">
            {reissueError}
          </p>
        ) : null}
      </section>

      <section className="space-y-3 border-t border-ink/15 pt-5" aria-labelledby="gd-linked">
        <SectionTitle id="gd-linked">Linked guardians</SectionTitle>
        {error ? (
          <p role="alert" className="text-sm text-danger-ink">
            {error}
          </p>
        ) : null}
        {detail.isLoading ? (
          <p className="text-sm text-ink/70">Loading guardians…</p>
        ) : detail.isError ? (
          <p role="alert" className="text-sm text-danger-ink">
            {formatApiError(detail.error, "Could not load the guardians")}
          </p>
        ) : links.length === 0 ? (
          <p className="text-sm text-ink/75">
            No guardians yet. Add one below so the school has a contact, then share the linking code.
          </p>
        ) : (
          <ul className="divide-y divide-ink/15 rounded-[var(--radius-nb-sm)] border border-ink">
            {links.map((link) =>
              editingId === link.guardian ? (
                <li key={link.id} className="p-3">
                  <form
                    className="grid gap-3 sm:grid-cols-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (editName.trim() || editPhone.trim() || editEmail.trim()) saveEdit.mutate(link.guardian);
                    }}
                  >
                    <div>
                      <Label htmlFor="gd-edit-name">Name</Label>
                      <Input id="gd-edit-name" value={editName} onChange={(e) => setEditName(e.target.value)} autoFocus />
                    </div>
                    <div>
                      <Label htmlFor="gd-edit-phone">Phone</Label>
                      <Input
                        id="gd-edit-phone"
                        type="tel"
                        inputMode="tel"
                        value={editPhone}
                        onChange={(e) => setEditPhone(e.target.value)}
                      />
                    </div>
                    <div>
                      <Label htmlFor="gd-edit-email">Email</Label>
                      <Input
                        id="gd-edit-email"
                        type="email"
                        value={editEmail}
                        onChange={(e) => setEditEmail(e.target.value)}
                      />
                    </div>
                    <div>
                      <Label htmlFor="gd-edit-rel">Relationship</Label>
                      <Select
                        id="gd-edit-rel"
                        value={editRel}
                        onChange={(e) => setEditRel(e.target.value as GuardianRelationship)}
                      >
                        {RELATIONSHIPS.map((rel) => (
                          <option key={rel.value} value={rel.value}>
                            {rel.label}
                          </option>
                        ))}
                      </Select>
                    </div>
                    <div className="flex gap-2 sm:col-span-2">
                      <Button
                        type="submit"
                        size="sm"
                        disabled={saveEdit.isPending || (!editName.trim() && !editPhone.trim() && !editEmail.trim())}
                      >
                        {saveEdit.isPending ? "Saving…" : "Save"}
                      </Button>
                      <Button type="button" variant="ghost" size="sm" onClick={() => setEditingId(null)}>
                        Cancel
                      </Button>
                    </div>
                  </form>
                </li>
              ) : (
                <li key={link.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 p-3">
                  <div className="min-w-0 space-y-1">
                    <p className="flex flex-wrap items-center gap-2 font-medium">
                      {link.guardian_full_name || "Unnamed guardian"}
                      {link.is_primary_contact ? <Badge variant="info">Primary</Badge> : null}
                      {link.user_email ? <Badge variant="success">Has account</Badge> : null}
                    </p>
                    <p className="text-sm text-ink/75">
                      {relationshipLabel(link.relationship_to_student)}
                      {link.guardian_phone_number ? (
                        <>
                          {" · "}
                          <span style={MONO}>{link.guardian_phone_number}</span>
                        </>
                      ) : null}
                    </p>
                    {link.user_email || link.guardian_email ? (
                      <p className="break-all text-sm text-ink/75">{link.user_email || link.guardian_email}</p>
                    ) : null}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    <EditButton label={linkLabel(link)} disabled={busy} onClick={() => startEdit(link)} />
                    {!link.is_primary_contact ? (
                      <Button variant="ghost" size="sm" disabled={busy} onClick={() => setPrimary.mutate(link)}>
                        Make primary
                      </Button>
                    ) : null}
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={busy}
                      onClick={() => {
                        setUnlinkError(null);
                        setPendingUnlink(link);
                      }}
                    >
                      Unlink
                    </Button>
                  </div>
                </li>
              ),
            )}
          </ul>
        )}
      </section>

      <section className="space-y-3 border-t border-ink/15 pt-5" aria-labelledby="gd-add">
        <SectionTitle id="gd-add">Add a guardian</SectionTitle>
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={submitNew}>
          <div>
            <Label htmlFor="gd-new-name">Full name</Label>
            <Input id="gd-new-name" value={newName} onChange={(e) => setNewName(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="gd-new-phone">Phone</Label>
            <Input
              id="gd-new-phone"
              type="tel"
              inputMode="tel"
              value={newPhone}
              onChange={(e) => setNewPhone(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="gd-new-email">Email</Label>
            <Input id="gd-new-email" type="email" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="gd-new-rel">Relationship</Label>
            <Select
              id="gd-new-rel"
              value={newRel}
              onChange={(e) => setNewRel(e.target.value as GuardianRelationship)}
            >
              {RELATIONSHIPS.map((rel) => (
                <option key={rel.value} value={rel.value}>
                  {rel.label}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 sm:col-span-2">
            <label className="flex items-center gap-2 text-sm text-ink/80">
              <input
                type="checkbox"
                checked={newPrimary || links.length === 0}
                disabled={links.length === 0}
                onChange={(e) => setNewPrimary(e.target.checked)}
              />
              Primary contact
            </label>
            <Button type="submit" size="sm" disabled={addNew.isPending || !canAdd}>
              {addNew.isPending ? "Adding…" : "Add and link"}
            </Button>
          </div>
          <p className="text-xs text-ink/70 sm:col-span-2">A name, phone or email is enough.</p>
        </form>
      </section>

      {unlinkedGuardians.length > 0 ? (
        <section className="space-y-3 border-t border-ink/15 pt-5" aria-labelledby="gd-existing-title">
          <SectionTitle id="gd-existing-title">Link an existing guardian</SectionTitle>
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (existingId) linkExisting.mutate();
            }}
          >
            <div className="min-w-0 flex-1">
              <Label htmlFor="gd-existing">Guardian</Label>
              <SearchPicker
                id="gd-existing"
                value={existingId}
                onChange={setExistingId}
                options={unlinkedGuardians.map((g) => ({
                  id: g.id,
                  label: `${guardianLabel(g)}${g.phone_number ? ` · ${g.phone_number}` : ""}`,
                  keywords: [g.phone_number, g.email].filter(Boolean).join(" "),
                }))}
                placeholder="Type a name, phone or email"
                emptyMessage="No guardian matches. Add them as a new guardian instead."
              />
            </div>
            <Button type="submit" variant="secondary" size="sm" disabled={linkExisting.isPending || !existingId}>
              {linkExisting.isPending ? "Linking…" : "Link"}
            </Button>
          </form>
          <p className="text-xs text-ink/70">For a sibling whose parent is already on file.</p>
        </section>
      ) : null}

      <ConfirmDeleteModal
        open={Boolean(pendingUnlink)}
        onClose={() => !unlink.isPending && setPendingUnlink(null)}
        onConfirm={() => pendingUnlink && unlink.mutate(pendingUnlink)}
        title={pendingUnlink ? `Unlink ${linkLabel(pendingUnlink)}?` : "Unlink guardian?"}
        description={`${
          pendingUnlink?.user_email ? "They" : "If they have a parent account, they"
        } will lose access to ${name || "this student"}'s results, attendance and fees. The guardian record stays, so you can link them again later.`}
        confirmLabel="Unlink"
        pendingLabel="Unlinking…"
        pending={unlink.isPending}
        error={unlinkError}
      />
    </div>
  );
}
