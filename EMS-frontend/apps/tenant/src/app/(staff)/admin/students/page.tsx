"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useState, type FormEvent } from "react";
import { ExportButton } from "@/components/exports/ExportButton";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  EditButton,
  DeleteButton,
  Card,
  CardBody,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Pager,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { ConfirmDeleteModal, CopyButton, Modal, Toast } from "@/components/ui/client";
import {
  GUARDIANS_DRAWER_ID,
  RELATIONSHIPS,
  StudentGuardiansDrawer,
} from "@/components/academics/StudentGuardiansDrawer";
import {
  academicsApi,
  type GuardianRelationship,
  type ParentStatus,
  type Student,
  type StudentListParams,
} from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { fetchPage, LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";

function studentName(s: Pick<Student, "full_name" | "first_name" | "last_name">) {
  return s.full_name || [s.first_name, s.last_name].filter(Boolean).join(" ");
}

const UNPLACED = "unplaced";
const EDIT_DRAWER_ID = "student-edit-drawer";
const STUDENT_FILTERS = { q: "", class: "", arm: "", parent: "" };

const PARENT_STATUS: Record<ParentStatus, { label: string; variant: "success" | "warning" | "default" }> = {
  linked: { label: "Linked", variant: "success" },
  pending: { label: "Code unused", variant: "warning" },
  none: { label: "No guardian", variant: "default" },
};
const PARENT_FILTER_OPTIONS: { value: ParentStatus; label: string }[] = [
  { value: "linked", label: "Linked" },
  { value: "pending", label: "Code not used yet" },
  { value: "none", label: "No guardian" },
];

function isParentStatus(value: string): value is ParentStatus {
  return value === "linked" || value === "pending" || value === "none";
}

export default function AdminStudentsPage() {
  return (
    <Suspense fallback={null}>
      <AdminStudentsInner />
    </Suspense>
  );
}

function AdminStudentsInner() {
  const qc = useQueryClient();
  const list = useListParams({ defaults: STUDENT_FILTERS });
  const debouncedSearch = list.filters.q;
  const classFilter = list.filters.class;
  const armFilter = list.filters.arm;
  const parentFilter = isParentStatus(list.filters.parent) ? list.filters.parent : undefined;
  const pageNo = list.page;
  const [adding, setAdding] = useState(false);

  const levels = useQuery({ queryKey: ["academics", "class-levels"], queryFn: academicsApi.classLevels.list });
  const arms = useQuery({ queryKey: ["academics", "arms"], queryFn: academicsApi.arms.list });
  const armsForClass = (arms.data ?? []).filter((a) => a.class_level === classFilter);

  const listParams: StudentListParams = {
    search: debouncedSearch,
    ...(classFilter === UNPLACED
      ? { placement: "unplaced" as const }
      : { class_level: classFilter, arm: armFilter }),
    ...(parentFilter ? { parent: parentFilter } : {}),
    page: pageNo,
  };
  const students = useQuery({
    queryKey: ["academics", "students", "page", listParams],
    queryFn: () => fetchPage<Student>("/api/academics/students/", listParams),
    placeholderData: keepPreviousData,
  });
  useClampPage(list, students);
  const rows = students.data?.results ?? [];
  const total = students.data?.count ?? 0;
  const filtering = Boolean(debouncedSearch || classFilter || parentFilter);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [dob, setDob] = useState("2015-04-12");
  const [gender, setGender] = useState("female");
  const [admission, setAdmission] = useState("");
  const [admissionDate, setAdmissionDate] = useState("2026-09-08");
  const [guardianName, setGuardianName] = useState("");
  const [guardianPhone, setGuardianPhone] = useState("");
  const [guardianEmail, setGuardianEmail] = useState("");
  const [guardianRel, setGuardianRel] = useState<GuardianRelationship>("guardian");
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<Student | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  // The student whose Guardians drawer is open.
  const [selected, setSelected] = useState<Student | null>(null);
  const [pendingReissue, setPendingReissue] = useState<Student | null>(null);
  const [reissueError, setReissueError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const closeToast = useCallback(() => setToast(null), []);
  const [editing, setEditing] = useState<Student | null>(null);
  const [editFirstName, setEditFirstName] = useState("");
  const [editLastName, setEditLastName] = useState("");
  const [editDob, setEditDob] = useState("");
  const [editGender, setEditGender] = useState("female");
  const [editAdmission, setEditAdmission] = useState("");
  const [editAdmissionDate, setEditAdmissionDate] = useState("");
  const [editError, setEditError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Student | null>(null);

  useEffect(() => {
    if (!copiedKey) return;
    const id = window.setTimeout(() => setCopiedKey(null), 2000);
    return () => window.clearTimeout(id);
  }, [copiedKey]);

  async function copyCode(code: string, key: string) {
    try {
      await navigator.clipboard.writeText(code);
      setError(null);
      setCopiedKey(key);
    } catch {
      setError("Could not copy the linking code.");
    }
  }

  function invalidateStudents() {
    void qc.invalidateQueries({ queryKey: ["academics", "students"] });
    void qc.invalidateQueries({ queryKey: ["academics", "student"] });
    void qc.invalidateQueries({ queryKey: ["academics", "guardians"] });
    void qc.invalidateQueries({ queryKey: ["academics", "guardian-links"] });
  }

  const create = useMutation({
    mutationFn: () => {
      const guardian =
        guardianName.trim() || guardianPhone.trim() || guardianEmail.trim()
          ? {
              full_name: guardianName.trim(),
              phone_number: guardianPhone.trim(),
              email: guardianEmail.trim(),
              relationship_to_student: guardianRel,
              is_primary_contact: true,
            }
          : undefined;
      return academicsApi.students.create({
        first_name: firstName,
        last_name: lastName,
        date_of_birth: dob,
        gender,
        admission_number: admission,
        admission_date: admissionDate,
        guardian,
      });
    },
    onSuccess: (student) => {
      setFirstName("");
      setLastName("");
      setAdmission("");
      setGuardianName("");
      setGuardianPhone("");
      setGuardianEmail("");
      setGuardianRel("guardian");
      setError(null);
      setCreated(student);
      setCopiedKey(null);
      setAdding(false);
      invalidateStudents();
    },
    onError: (err) => {
      setError(formatApiError(err, "Create failed"));
    },
  });

  function startEdit(student: Student) {
    setEditing(student);
    setEditFirstName(student.first_name ?? "");
    setEditLastName(student.last_name ?? "");
    setEditDob(student.date_of_birth ?? "");
    setEditGender(student.gender || "female");
    setEditAdmission(student.admission_number ?? "");
    setEditAdmissionDate(student.admission_date ?? "");
    setEditError(null);
  }

  function closeEdit() {
    setEditing(null);
    setEditError(null);
  }

  function submitEdit(e: FormEvent) {
    e.preventDefault();
    if (
      !editing ||
      updateStudent.isPending ||
      !editFirstName.trim() ||
      !editLastName.trim() ||
      !editAdmission.trim() ||
      !editDob ||
      !editAdmissionDate
    )
      return;
    updateStudent.mutate(editing.id);
  }

  const updateStudent = useMutation({
    mutationFn: (id: string) =>
      academicsApi.students.update(id, {
        first_name: editFirstName.trim(),
        last_name: editLastName.trim(),
        date_of_birth: editDob,
        gender: editGender,
        admission_number: editAdmission.trim(),
        admission_date: editAdmissionDate,
      }),
    onSuccess: (student) => {
      setCreated((prev) => (prev?.id === student.id ? { ...prev, ...student } : prev));
      closeEdit();
      setError(null);
      invalidateStudents();
      setToast(`Saved ${studentName(student) || "the student"}.`);
    },
    onError: (err) => {
      setEditError(formatApiError(err, "Could not update student"));
    },
  });

  const removeStudent = useMutation({
    mutationFn: (id: string) => academicsApi.students.remove(id),
    onSuccess: (_data, id) => {
      setPendingDelete(null);
      setError(null);
      setCreated((prev) => (prev?.id === id ? null : prev));
      setSelected((current) => (current?.id === id ? null : current));
      if (editing?.id === id) closeEdit();
      invalidateStudents();
    },
    onError: (err) => {
      setPendingDelete(null);
      setError(formatApiError(err, "Could not delete student"));
    },
  });

  const regenerate = useMutation({
    mutationFn: (student: Student) => academicsApi.students.regenerateLinkingCode(student.id),
    onSuccess: (fresh, student) => {
      setError(null);
      setReissueError(null);
      setPendingReissue(null);
      setCreated((prev) => (prev?.id === fresh.id ? fresh : prev));
      invalidateStudents();
      const who = studentName(student) || "this student";
      setToast(
        fresh.linking_code ? `New linking code for ${who}: ${fresh.linking_code}` : `New linking code issued for ${who}.`,
      );
    },
    onError: (err) => {
      const message = formatApiError(err, "Could not issue a new linking code");
      // Shown where the admin is looking: the confirm, the drawer, or the page.
      if (pendingReissue || selected) setReissueError(message);
      else setError(message);
    },
  });

  /** A live code is confirmed first, because reissuing stops it working. */
  function requestReissue(student: Student, code: string | null) {
    setReissueError(null);
    if (code) setPendingReissue({ ...student, linking_code: code });
    else regenerate.mutate(student);
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Students"
        description="Admission numbers, parent contacts, and linking codes. Open a student for their full record."
        actions={
          <div className="flex flex-wrap items-start gap-2">
            <Button size="sm" onClick={() => { setError(null); setAdding(true); }}>
              Add student
            </Button>
            <Link href="/admin/students/import">
              <Button size="sm" variant="secondary">Import from Excel / CSV</Button>
            </Link>
            <Link href="/admin/setup/parents">
              <Button size="sm" variant="secondary">Invite parents</Button>
            </Link>
            <ExportButton
              kind="students"
              name="students"
              params={{
                search: debouncedSearch,
                ...(classFilter && classFilter !== UNPLACED ? { class_level: classFilter } : {}),
                ...(armFilter ? { arm: armFilter } : {}),
              }}
            />
          </div>
        }
      />
      {error ? <p className="text-sm text-danger">{error}</p> : null}
      {created?.linking_code ? (
            <div className="flex flex-wrap items-center gap-3 rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-success px-4 py-3">
              <p className="text-sm text-ink/80">
                Linking code for {studentName(created) || "this student"}. The parent enters it at{" "}
                <span style={{ fontFamily: "var(--font-mono)" }}>/link-student</span>.
              </p>
              <span className="text-lg tracking-wide" style={{ fontFamily: "var(--font-mono)" }}>
                {created.linking_code}
              </span>
              <CopyButton
                label={`linking code ${created.linking_code}`}
                copied={copiedKey === "created"}
                onCopy={() => void copyCode(created.linking_code!, "created")}
              />
            </div>
          ) : null}
      <Modal
        open={adding}
        onClose={() => !create.isPending && setAdding(false)}
        title="Add a student"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setAdding(false)} disabled={create.isPending}>
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={create.isPending || !firstName || !lastName || !admission}
              onClick={() => create.mutate()}
            >
              {create.isPending ? "Adding…" : "Add student"}
            </Button>
          </>
        }
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <Label htmlFor="fn">First name</Label>
            <Input id="fn" value={firstName} onChange={(e) => setFirstName(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="ln">Last name</Label>
            <Input id="ln" value={lastName} onChange={(e) => setLastName(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="dob">Date of birth</Label>
            <Input id="dob" type="date" value={dob} onChange={(e) => setDob(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="gender">Gender</Label>
            <Select id="gender" value={gender} onChange={(e) => setGender(e.target.value)}>
              <option value="female">Female</option>
              <option value="male">Male</option>
              <option value="other">Other</option>
            </Select>
          </div>
          <div>
            <Label htmlFor="adm">Admission #</Label>
            <Input id="adm" value={admission} onChange={(e) => setAdmission(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="adm-date">Admission date</Label>
            <Input
              id="adm-date"
              type="date"
              value={admissionDate}
              onChange={(e) => setAdmissionDate(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="g-name">Guardian name</Label>
            <Input
              id="g-name"
              value={guardianName}
              onChange={(e) => setGuardianName(e.target.value)}
              placeholder="Optional"
            />
          </div>
          <div>
            <Label htmlFor="g-phone">Guardian phone</Label>
            <Input
              id="g-phone"
              value={guardianPhone}
              onChange={(e) => setGuardianPhone(e.target.value)}
              placeholder="Optional"
            />
          </div>
          <div>
            <Label htmlFor="g-email">Guardian email</Label>
            <Input
              id="g-email"
              type="email"
              value={guardianEmail}
              onChange={(e) => setGuardianEmail(e.target.value)}
              placeholder="Optional"
            />
          </div>
          <div>
            <Label htmlFor="g-rel">Relationship</Label>
            <Select
              id="g-rel"
              value={guardianRel}
              onChange={(e) => setGuardianRel(e.target.value as GuardianRelationship)}
            >
              {RELATIONSHIPS.map((rel) => (
                <option key={rel.value} value={rel.value}>
                  {rel.label}
                </option>
              ))}
            </Select>
          </div>
          {error ? <p className="text-sm text-danger sm:col-span-2">{error}</p> : null}
          <p className="text-xs text-ink/60 sm:col-span-2">
            A linking code for the parent is made when you add the student.
          </p>
        </div>
      </Modal>
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-[14rem] flex-1 sm:max-w-sm">
          <Label htmlFor="st-search">Search</Label>
          <Input
            id="st-search"
            placeholder="Name or admission number"
            value={list.searchInput}
            onChange={(e) => list.setSearch(e.target.value)}
          />
        </div>
        <div>
          <Label htmlFor="st-class">Class this term</Label>
          <Select
            id="st-class"
            value={classFilter}
            onChange={(e) => {
              list.setFilters({ class: e.target.value, arm: "" });
            }}
          >
            <option value="">All students</option>
            {(levels.data ?? []).map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
            <option value={UNPLACED}>Not in a class</option>
          </Select>
        </div>
        {classFilter && classFilter !== UNPLACED && armsForClass.length > 0 ? (
          <div>
            <Label htmlFor="st-arm">Arm</Label>
            <Select id="st-arm" value={armFilter} onChange={(e) => list.setFilter("arm", e.target.value)}>
              <option value="">All arms</option>
              {armsForClass.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
          </div>
        ) : null}
        <div>
          <Label htmlFor="st-parent">Parent</Label>
          <Select
            id="st-parent"
            value={parentFilter ?? ""}
            onChange={(e) => list.setFilter("parent", e.target.value)}
          >
            <option value="">Any</option>
            {PARENT_FILTER_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </div>
        <p className="pb-2 text-sm text-ink/70" aria-live="polite">
          {students.isFetching && !students.isLoading ? "Updating…" : `${total} ${total === 1 ? "student" : "students"}`}
        </p>
      </div>
      <Card>
        <CardBody className="p-0">
          {students.isLoading ? (
            <p className="p-4 text-sm text-ink/70">Loading…</p>
          ) : total === 0 ? (
            <div className="p-4">
              {filtering ? (
                <EmptyState
                  headline="No students match"
                  body="Try another name, class, arm or parent status."
                />
              ) : (
                <EmptyState
                  headline="No students yet"
                  body="Use Add student or Import from Excel / CSV. A linking code is issued automatically for the parent."
                />
              )}
            </div>
          ) : (
            <Table bare stack>
              <THead>
                <TR>
                  <TH>Name</TH>
                  <TH>Admission</TH>
                  <TH>Class</TH>
                  <TH>Parent</TH>
                  <TH>Linking code</TH>
                  <TH>Actions</TH>
                </TR>
              </THead>
              <TBody>
                {rows.map((s) => (
                  <TR
                    key={s.id}
                    className={selected?.id === s.id || editing?.id === s.id ? "bg-ink/[0.06]" : undefined}
                  >
                    <TD>
                      <Link href={`/admin/students/${s.id}`} className="font-medium underline-offset-2 hover:underline">
                        {studentName(s) || "—"}
                      </Link>
                    </TD>
                    <TD className="whitespace-nowrap" style={{ fontFamily: "var(--font-mono)" }}>
                      {s.admission_number ?? "—"}
                    </TD>
                    <TD className="whitespace-nowrap">
                      {s.class_level_name ? (
                        `${s.class_level_name} ${s.arm_name ?? ""}`.trim()
                      ) : (
                        <span className="text-ink/70">Not placed</span>
                      )}
                    </TD>
                    <TD>
                      {s.parent_status ? (
                        <Badge variant={PARENT_STATUS[s.parent_status].variant}>
                          {PARENT_STATUS[s.parent_status].label}
                        </Badge>
                      ) : null}
                    </TD>
                    <TD>
                      {s.linking_code ? (
                        <span className="inline-flex items-center gap-1">
                          <span style={{ fontFamily: "var(--font-mono)" }}>{s.linking_code}</span>
                          <CopyButton
                            label={`linking code ${s.linking_code}`}
                            copied={copiedKey === s.id}
                            onCopy={() => void copyCode(s.linking_code!, s.id)}
                          />
                        </span>
                      ) : (
                        <span className="text-ink/70">Used</span>
                      )}
                    </TD>
                    <TD className="pl-1">
                      <span className="inline-flex flex-wrap items-center gap-1 xl:flex-nowrap">
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={regenerate.isPending}
                          onClick={() => requestReissue(s, s.linking_code ?? null)}
                        >
                          {s.linking_code ? "Reissue" : "Issue new"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-haspopup="dialog"
                          aria-expanded={selected?.id === s.id}
                          aria-controls={selected?.id === s.id ? GUARDIANS_DRAWER_ID : undefined}
                          onClick={() => {
                            setReissueError(null);
                            setSelected(s);
                          }}
                        >
                          Guardians
                        </Button>
                        <EditButton
                          label={studentName(s) || "student"}
                          disabled={updateStudent.isPending || removeStudent.isPending}
                          aria-haspopup="dialog"
                          aria-expanded={editing?.id === s.id}
                          aria-controls={editing?.id === s.id ? EDIT_DRAWER_ID : undefined}
                          onClick={() => startEdit(s)}
                        />
                        <DeleteButton
                          label={studentName(s) || "student"}
                          disabled={removeStudent.isPending}
                          onClick={() => setPendingDelete(s)}
                        />
                      </span>
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardBody>
      </Card>
      <Pager
        label="Students"
        page={pageNo}
        pageSize={LIST_PAGE_SIZE}
        count={total}
        onPage={list.setPage}
        busy={students.isFetching}
        noun={["student", "students"]}
      />
      <Modal
        open={Boolean(editing)}
        onClose={() => !updateStudent.isPending && closeEdit()}
        variant="drawer"
        id={EDIT_DRAWER_ID}
        title={
          editing
            ? `Edit — ${studentName(editing) || "Student"}${editing.admission_number ? ` · ${editing.admission_number}` : ""}`
            : "Edit student"
        }
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={closeEdit} disabled={updateStudent.isPending}>
              Cancel
            </Button>
            <Button
              type="submit"
              form="student-edit-form"
              size="sm"
              disabled={
                updateStudent.isPending ||
                !editFirstName.trim() ||
                !editLastName.trim() ||
                !editAdmission.trim() ||
                !editDob ||
                !editAdmissionDate
              }
            >
              {updateStudent.isPending ? "Saving…" : "Save changes"}
            </Button>
          </>
        }
      >
        <form id="student-edit-form" className="grid gap-3 sm:grid-cols-2" onSubmit={submitEdit}>
          <div>
            <Label htmlFor="edit-fn">First name</Label>
            <Input
              id="edit-fn"
              value={editFirstName}
              onChange={(e) => setEditFirstName(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="edit-ln">Last name</Label>
            <Input
              id="edit-ln"
              value={editLastName}
              onChange={(e) => setEditLastName(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="edit-dob">Date of birth</Label>
            <Input
              id="edit-dob"
              type="date"
              value={editDob}
              onChange={(e) => setEditDob(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="edit-gender">Gender</Label>
            <Select
              id="edit-gender"
              value={editGender}
              onChange={(e) => setEditGender(e.target.value)}
            >
              <option value="female">Female</option>
              <option value="male">Male</option>
              <option value="other">Other</option>
            </Select>
          </div>
          <div>
            <Label htmlFor="edit-adm">Admission #</Label>
            <Input
              id="edit-adm"
              value={editAdmission}
              onChange={(e) => setEditAdmission(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="edit-adm-date">Admission date</Label>
            <Input
              id="edit-adm-date"
              type="date"
              value={editAdmissionDate}
              onChange={(e) => setEditAdmissionDate(e.target.value)}
            />
          </div>
          {editError ? (
            <p role="alert" className="text-sm text-danger sm:col-span-2">
              {editError}
            </p>
          ) : null}
        </form>
      </Modal>

      <ConfirmDeleteModal
        open={Boolean(pendingDelete)}
        onClose={() => setPendingDelete(null)}
        onConfirm={() => {
          if (pendingDelete) removeStudent.mutate(pendingDelete.id);
        }}
        title={
          pendingDelete
            ? `Delete ${studentName(pendingDelete) || "this student"}?`
            : "Delete student?"
        }
        description="This cannot be undone. Students with invoices or other protected records cannot be deleted."
        pending={removeStudent.isPending}
      />

      <StudentGuardiansDrawer
        student={selected}
        name={selected ? studentName(selected) : ""}
        onClose={() => setSelected(null)}
        onCopyCode={(code) => void copyCode(code, "drawer")}
        copied={copiedKey === "drawer"}
        onReissue={requestReissue}
        reissuing={regenerate.isPending}
        reissueError={pendingReissue ? null : reissueError}
        onNotify={setToast}
      />

      <ConfirmDeleteModal
        open={Boolean(pendingReissue)}
        onClose={() => {
          if (regenerate.isPending) return;
          setPendingReissue(null);
          setReissueError(null);
        }}
        onConfirm={() => pendingReissue && regenerate.mutate(pendingReissue)}
        title={
          pendingReissue ? `Reissue the code for ${studentName(pendingReissue) || "this student"}?` : "Reissue code?"
        }
        description={`The current code${
          pendingReissue?.linking_code ? ` ${pendingReissue.linking_code}` : ""
        } stops working straight away. A parent who has it on a slip, WhatsApp or email will need the new one. Parents already linked keep their access.`}
        confirmLabel="Reissue code"
        pendingLabel="Issuing…"
        tone="primary"
        pending={regenerate.isPending}
        error={pendingReissue ? reissueError : null}
      />

      <Toast open={Boolean(toast)} message={toast ?? ""} onClose={closeToast} durationMs={4000} />
    </div>
  );
}
