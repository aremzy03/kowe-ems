"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { StudentSearchField } from "@/components/academics/StudentSearchField";
import {
  Button,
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
import { ConfirmDeleteModal } from "@/components/ui/client";
import {
  academicsApi,
  currentTerm,
  type Enrollment,
  type EnrollmentStatus,
  type Session,
  type Term,
} from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";

/** ``term`` absent = the current term; ``all`` = every term. */
const ALL_TERMS = "all";
const ENROLLMENT_FILTERS = { q: "", term: "", class: "", arm: "", status: "" };

const ENROLLMENT_STATUSES: { value: EnrollmentStatus; label: string }[] = [
  { value: "active", label: "Active" },
  { value: "withdrawn", label: "Withdrawn" },
  { value: "graduated", label: "Graduated" },
];

function enrollmentLabel(row: Enrollment) {
  const who = row.student_name || "this enrollment";
  const when = [row.session_name, row.term_name].filter(Boolean).join(" · ");
  return when ? `${who} (${when})` : who;
}

function termOptionLabel(term: Term, sessions: Session[]) {
  const session = sessions.find((s) => s.id === term.session);
  return session ? `${session.name} · ${term.name}` : term.name;
}

export default function AdminEnrollmentPage() {
  return (
    <Suspense fallback={null}>
      <AdminEnrollmentInner />
    </Suspense>
  );
}

function AdminEnrollmentInner() {
  const qc = useQueryClient();
  const list = useListParams({ defaults: ENROLLMENT_FILTERS });
  const sessions = useQuery({
    queryKey: ["academics", "sessions"],
    queryFn: () => academicsApi.sessions.list(),
  });
  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  const classLevels = useQuery({
    queryKey: ["academics", "class-levels"],
    queryFn: () => academicsApi.classLevels.list(),
  });
  const arms = useQuery({
    queryKey: ["academics", "arms"],
    queryFn: () => academicsApi.arms.list(),
  });

  // Default to the current term (D5). Wait for terms before the first
  // request so the page doesn't load every term and then narrow.
  const current = currentTerm(terms.data);
  const termFilter = list.filters.term || current?.id || "";
  const listParams = {
    term: termFilter === ALL_TERMS ? undefined : termFilter || undefined,
    class_level: list.filters.class || undefined,
    arm: list.filters.arm || undefined,
    status: (list.filters.status || undefined) as EnrollmentStatus | undefined,
    search: list.filters.q || undefined,
    page: list.page,
  };
  const enrollments = useQuery({
    queryKey: ["academics", "enrollments", "page", listParams],
    queryFn: () => academicsApi.enrollments.page(listParams),
    enabled: terms.isSuccess || terms.isError,
    placeholderData: keepPreviousData,
  });
  useClampPage(list, enrollments);
  const total = enrollments.data?.count ?? 0;
  const filtering = Boolean(
    list.filters.q || list.filters.class || list.filters.status || list.filters.term,
  );
  const filterArms = (arms.data ?? []).filter((a) => a.class_level === list.filters.class);

  const [student, setStudent] = useState("");
  const [session, setSession] = useState("");
  const [term, setTerm] = useState("");

  // The setup banner links each student still waiting for a class here as
  // ?student=<id>: pick that student and the current term, leaving the class.
  const presetStudent = useSearchParams().get("student") ?? "";
  useEffect(() => {
    if (presetStudent) setStudent(presetStudent);
  }, [presetStudent]);
  useEffect(() => {
    if (!presetStudent || !current) return;
    setSession((s) => s || current.session);
    setTerm((t) => t || current.id);
  }, [presetStudent, current]);
  const presetLabel = useQuery({
    queryKey: ["academics", "students", "one", presetStudent],
    queryFn: () => academicsApi.students.get(presetStudent),
    enabled: Boolean(presetStudent),
    select: (s) => s.full_name || [s.first_name, s.last_name].filter(Boolean).join(" "),
  });
  const [classLevel, setClassLevel] = useState("");
  const [arm, setArm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Enrollment | null>(null);

  const termsForSession = useMemo(
    () =>
      (terms.data ?? []).filter((t) => !session || t.session === session),
    [terms.data, session],
  );

  const armsForClass = useMemo(
    () =>
      (arms.data ?? []).filter(
        (a) => !classLevel || a.class_level === classLevel,
      ),
    [arms.data, classLevel],
  );

  const create = useMutation({
    mutationFn: () =>
      academicsApi.enrollments.create({
        student,
        session,
        term,
        class_level: classLevel,
        arm,
      }),
    onSuccess: () => {
      setStudent("");
      setSession("");
      setTerm("");
      setClassLevel("");
      setArm("");
      setError(null);
      void qc.invalidateQueries({ queryKey: ["academics", "enrollments"] });
    },
    onError: (err) => {
      setError(formatApiError(err, "Could not enroll student"));
    },
  });

  const updateStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: EnrollmentStatus }) =>
      academicsApi.enrollments.update(id, { status }),
    onSuccess: () => {
      setError(null);
      void qc.invalidateQueries({ queryKey: ["academics", "enrollments"] });
    },
    onError: (err) => {
      setError(formatApiError(err, "Could not update enrollment"));
    },
  });

  const removeEnrollment = useMutation({
    mutationFn: (id: string) => academicsApi.enrollments.remove(id),
    onSuccess: () => {
      setPendingDelete(null);
      setError(null);
      void qc.invalidateQueries({ queryKey: ["academics", "enrollments"] });
    },
    onError: (err) => {
      setPendingDelete(null);
      setError(formatApiError(err, "Could not delete enrollment"));
    },
  });

  const catalogsLoading =
    sessions.isLoading ||
    terms.isLoading ||
    classLevels.isLoading ||
    arms.isLoading;

  const canEnroll =
    Boolean(student) &&
    Boolean(session) &&
    Boolean(term) &&
    Boolean(classLevel) &&
    Boolean(arm) &&
    !create.isPending;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Enrollment"
        description="Place students into classes for a term"
      />
      {error ? <p className="text-sm text-danger">{error}</p> : null}
      <Card>
        <CardBody className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <Label htmlFor="enroll-student">Student</Label>
            <StudentSearchField
              id="enroll-student"
              value={student}
              selectedLabel={student && student === presetStudent ? presetLabel.data : undefined}
              disabled={create.isPending}
              onChange={(id) => setStudent(id)}
            />
          </div>
          <div>
            <Label htmlFor="enroll-session">Session</Label>
            <Select
              id="enroll-session"
              value={session}
              disabled={catalogsLoading}
              onChange={(e) => {
                setSession(e.target.value);
                setTerm("");
              }}
            >
              <option value="">
                {sessions.isLoading ? "Loading…" : "Choose session"}
              </option>
              {(sessions.data ?? []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="enroll-term">Term</Label>
            <Select
              id="enroll-term"
              value={term}
              disabled={catalogsLoading || !session}
              onChange={(e) => setTerm(e.target.value)}
            >
              <option value="">
                {!session
                  ? "Choose session first"
                  : terms.isLoading
                    ? "Loading…"
                    : "Choose term"}
              </option>
              {termsForSession.map((t) => (
                <option key={t.id} value={t.id}>
                  {termOptionLabel(t, sessions.data ?? [])}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="enroll-class">Class level</Label>
            <Select
              id="enroll-class"
              value={classLevel}
              disabled={catalogsLoading}
              onChange={(e) => {
                setClassLevel(e.target.value);
                setArm("");
              }}
            >
              <option value="">
                {classLevels.isLoading ? "Loading…" : "Choose class"}
              </option>
              {(classLevels.data ?? []).map((level) => (
                <option key={level.id} value={level.id}>
                  {level.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="enroll-arm">Arm</Label>
            <Select
              id="enroll-arm"
              value={arm}
              disabled={catalogsLoading || !classLevel}
              onChange={(e) => setArm(e.target.value)}
            >
              <option value="">
                {!classLevel
                  ? "Choose class first"
                  : arms.isLoading
                    ? "Loading…"
                    : "Choose arm"}
              </option>
              {armsForClass.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex items-end">
            <Button
              size="sm"
              disabled={!canEnroll}
              onClick={() => create.mutate()}
            >
              Enroll
            </Button>
          </div>
        </CardBody>
      </Card>
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-full min-w-0 sm:w-64">
          <Label htmlFor="enr-search">Search</Label>
          <Input
            id="enr-search"
            type="search"
            placeholder="Name or admission number"
            autoComplete="off"
            value={list.searchInput}
            onChange={(e) => list.setSearch(e.target.value)}
          />
        </div>
        <div className="w-full sm:w-56">
          <Label htmlFor="enr-term">Term</Label>
          <Select
            id="enr-term"
            value={termFilter}
            onChange={(e) =>
              list.setFilter("term", e.target.value === current?.id ? "" : e.target.value)
            }
          >
            {!current ? <option value="">Choose a term</option> : null}
            {(terms.data ?? []).map((t) => (
              <option key={t.id} value={t.id}>
                {termOptionLabel(t, sessions.data ?? [])}
                {t.id === current?.id ? " (current)" : ""}
              </option>
            ))}
            <option value={ALL_TERMS}>All terms</option>
          </Select>
        </div>
        <div className="w-[calc(50%-0.375rem)] sm:w-40">
          <Label htmlFor="enr-class">Class</Label>
          <Select
            id="enr-class"
            value={list.filters.class}
            onChange={(e) => list.setFilters({ class: e.target.value, arm: "" })}
          >
            <option value="">All classes</option>
            {(classLevels.data ?? []).map((level) => (
              <option key={level.id} value={level.id}>
                {level.name}
              </option>
            ))}
          </Select>
        </div>
        {list.filters.class && filterArms.length > 0 ? (
          <div className="w-[calc(50%-0.375rem)] sm:w-32">
            <Label htmlFor="enr-arm">Arm</Label>
            <Select
              id="enr-arm"
              value={list.filters.arm}
              onChange={(e) => list.setFilter("arm", e.target.value)}
            >
              <option value="">All arms</option>
              {filterArms.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
          </div>
        ) : null}
        <div className="w-[calc(50%-0.375rem)] sm:w-40">
          <Label htmlFor="enr-status">Status</Label>
          <Select
            id="enr-status"
            value={list.filters.status}
            onChange={(e) => list.setFilter("status", e.target.value)}
          >
            <option value="">Any status</option>
            {ENROLLMENT_STATUSES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </div>
      </div>
      <Card>
        <CardBody className="p-0">
          {enrollments.isLoading || (!enrollments.data && enrollments.isPending) ? (
            <p className="p-4 text-sm text-ink/70">Loading…</p>
          ) : enrollments.isError ? (
            <p className="p-4 text-sm text-danger">
              {enrollments.error instanceof Error
                ? enrollments.error.message
                : "Failed to load"}
            </p>
          ) : total === 0 ? (
            <div className="p-4">
              {filtering ? (
                <EmptyState
                  headline="No enrollments match"
                  body="Try another term, class, status or name."
                />
              ) : (
                <EmptyState
                  headline="No enrollments this term"
                  body="Place a student into a class for the current term, or switch the term filter to see earlier ones."
                />
              )}
            </div>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Student</TH>
                  <TH>Session / term</TH>
                  <TH>Class</TH>
                  <TH>Arm</TH>
                  <TH>Status</TH>
                  <TH>Actions</TH>
                </TR>
              </THead>
              <TBody>
                {(enrollments.data?.results ?? []).map((e) => {
                  const status = (e.status || "active") as EnrollmentStatus;
                  const known = ENROLLMENT_STATUSES.some((s) => s.value === status);
                  return (
                    <TR key={e.id}>
                      <TD>
                        <span className="font-medium">
                          {e.student_name ?? "—"}
                        </span>
                        {e.student_admission_number ? (
                          <span
                            className="mt-0.5 block text-xs text-ink/65"
                            style={{ fontFamily: "var(--font-mono)" }}
                          >
                            {e.student_admission_number}
                          </span>
                        ) : null}
                      </TD>
                      <TD>
                        {[e.session_name, e.term_name]
                          .filter(Boolean)
                          .join(" · ") || "—"}
                      </TD>
                      <TD>{e.class_level_name ?? "—"}</TD>
                      <TD>{e.arm_name ?? "—"}</TD>
                      <TD>
                        <Select
                          aria-label={`Status for ${e.student_name ?? "enrollment"}`}
                          value={known ? status : "active"}
                          disabled={updateStatus.isPending || removeEnrollment.isPending}
                          onChange={(ev) =>
                            updateStatus.mutate({
                              id: e.id,
                              status: ev.target.value as EnrollmentStatus,
                            })
                          }
                        >
                          {ENROLLMENT_STATUSES.map((option) => (
                            <option key={option.value} value={option.value}>
                              {option.label}
                            </option>
                          ))}
                        </Select>
                      </TD>
                      <TD>
                        <DeleteButton
                          label={`enrollment for ${e.student_name ?? "student"}`}
                          disabled={removeEnrollment.isPending}
                          onClick={() => setPendingDelete(e)}
                        />
                      </TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
          )}
        </CardBody>
        {total > 0 ? (
          <div className="border-t border-ink/15 px-4 py-3">
            <Pager
              label="Enrollments"
              page={list.page}
              pageSize={LIST_PAGE_SIZE}
              count={total}
              onPage={list.setPage}
              busy={enrollments.isFetching}
              noun={["enrollment", "enrollments"]}
            />
          </div>
        ) : null}
      </Card>

      <ConfirmDeleteModal
        open={Boolean(pendingDelete)}
        onClose={() => setPendingDelete(null)}
        onConfirm={() => {
          if (pendingDelete) removeEnrollment.mutate(pendingDelete.id);
        }}
        title={
          pendingDelete
            ? `Delete enrollment for ${enrollmentLabel(pendingDelete)}?`
            : "Delete enrollment?"
        }
        description="This removes the placement. Prefer withdraw or graduate if the student left the class but the record should stay."
        pending={removeEnrollment.isPending}
      />
    </div>
  );
}
