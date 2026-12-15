"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, buttonClass, Label, PageHeader, Select } from "@/components/ui";
import { BulkAssignPanel, CopyTermPanel } from "@/components/assignments/BulkTools";
import { FormTeachersPanel } from "@/components/assignments/FormTeachersPanel";
import { SubjectTeachersPanel } from "@/components/assignments/SubjectTeachersPanel";
import { NextStepLine, StepTabs, type NextAction } from "@/components/setup/StepTabs";
import {
  academicsApi,
  currentTerm,
  type Arm,
  type ClassLevel,
  type ClassSubjectAssignment,
  type ClassTeacherAssignment,
  type Subject,
  type Term,
} from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { membershipsApi, type SchoolMembership } from "@/lib/api/memberships";
import {
  classRows,
  countedRows,
  formTeacherFor,
  plural,
  shortList,
  subjectCoverage,
  teacherNames,
  termLabel,
  termsInOrder,
} from "@/lib/assignments";
import { useAppSession } from "@/lib/auth/use-app-session";
import { usePageTitle } from "@/lib/use-page-title";

type AssignmentsTab = "form" | "subjects";

const TAB_ITEMS: { key: AssignmentsTab; label: string }[] = [
  { key: "form", label: "Form teachers" },
  { key: "subjects", label: "Subject teachers" },
];

// Stable empties, so memos don't rerun on every render while loading.
const NO_TERMS: Term[] = [];
const NO_LEVELS: ClassLevel[] = [];
const NO_ARMS: Arm[] = [];
const NO_SUBJECTS: Subject[] = [];
const NO_MEMBERS: SchoolMembership[] = [];
const NO_SUBJECT_ROWS: ClassSubjectAssignment[] = [];
const NO_FORM_ROWS: ClassTeacherAssignment[] = [];

function focusSoon(id: string) {
  window.setTimeout(() => document.getElementById(id)?.focus(), 60);
}

export default function AdminAssignmentsPage() {
  const router = useRouter();
  const { schoolName } = useAppSession();
  usePageTitle("Assignments", schoolName);

  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: () => academicsApi.terms.list() });
  const levels = useQuery({ queryKey: ["academics", "class-levels"], queryFn: () => academicsApi.classLevels.list() });
  const arms = useQuery({ queryKey: ["academics", "arms"], queryFn: () => academicsApi.arms.list() });
  const subjects = useQuery({ queryKey: ["academics", "subjects"], queryFn: () => academicsApi.subjects.list() });
  const members = useQuery({
    queryKey: ["memberships", "members", "teacher", "active"],
    queryFn: () => membershipsApi.members.list({ role: "teacher", is_active: true }),
  });

  const termList = useMemo(() => termsInOrder(terms.data ?? NO_TERMS), [terms.data]);
  const [termId, setTermId] = useState("");
  // ?term= and ?tab= are read once on mount; changes go back into the
  // address with replaceState, so a refresh or a shared link lands here.
  const [tab, setTab] = useState<AssignmentsTab>("form");
  const tabSettled = useRef(false);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const fromUrl = params.get("tab");
    if (fromUrl === "form" || fromUrl === "subjects") {
      tabSettled.current = true;
      setTab(fromUrl);
    }
    const term = params.get("term");
    if (term) setTermId(term);
  }, []);
  // Default to the current term, else the latest one.
  const term =
    termList.find((t) => t.id === termId) ?? currentTerm(termList) ?? termList[termList.length - 1];

  function setUrl(key: string, value: string) {
    const url = new URL(window.location.href);
    url.searchParams.set(key, value);
    window.history.replaceState(window.history.state, "", url);
  }
  function goTab(next: AssignmentsTab) {
    tabSettled.current = true;
    setTab(next);
    setUrl("tab", next);
  }

  const subjectRows = useQuery({
    queryKey: ["academics", "class-subject-assignments", { term: term?.id }],
    queryFn: () => academicsApi.classSubjectAssignments.list(term!.id),
    enabled: Boolean(term),
  });
  const formRows = useQuery({
    queryKey: ["academics", "class-teacher-assignments", { term: term?.id }],
    queryFn: () => academicsApi.classTeacherAssignments.list(term!.id),
    enabled: Boolean(term),
  });

  // The term before this one, to offer copying its teachers.
  const termIndex = term ? termList.findIndex((t) => t.id === term.id) : -1;
  const previousTerm = termIndex > 0 ? termList[termIndex - 1] : undefined;
  const thisTermEmpty = subjectRows.isSuccess && formRows.isSuccess && !subjectRows.data.length && !formRows.data.length;
  const previousSubjects = useQuery({
    queryKey: ["academics", "class-subject-assignments", { term: previousTerm?.id }],
    queryFn: () => academicsApi.classSubjectAssignments.list(previousTerm!.id),
    enabled: Boolean(previousTerm) && thisTermEmpty,
  });
  const inUse = useQuery({
    queryKey: ["academics", "classes-in-use", { term: term?.id }],
    queryFn: () => academicsApi.classSubjectAssignments.classesInUse(term!.id),
    enabled: Boolean(term),
  });
  const canCopyPrevious = Boolean(previousTerm) && thisTermEmpty && (previousSubjects.data?.length ?? 0) > 0;

  const levelList = levels.data ?? NO_LEVELS;
  const armList = arms.data ?? NO_ARMS;
  const subjectList = useMemo(
    () => [...(subjects.data ?? NO_SUBJECTS)].sort((a, b) => a.name.localeCompare(b.name)),
    [subjects.data],
  );
  const memberList = members.data ?? NO_MEMBERS;
  const rows = useMemo(() => classRows(levelList, armList), [levelList, armList]);
  const names = useMemo(() => teacherNames(memberList), [memberList]);
  const teachers = useMemo(
    () =>
      memberList
        .map((m) => ({ id: m.user, name: names.get(m.user) ?? m.email, email: m.email }))
        .sort((a, b) => a.name.localeCompare(b.name)),
    [memberList, names],
  );
  const subjectAssignments = subjectRows.data ?? NO_SUBJECT_ROWS;
  const formAssignments = formRows.data ?? NO_FORM_ROWS;

  const [openArm, setOpenArm] = useState<string | null>(null);
  const [tool, setTool] = useState<"bulk" | "copy" | null>(null);

  const [statusText, setStatusText] = useState("");
  const statusSeq = useRef(0);
  function announce(message: string) {
    const seq = statusSeq.current + 1;
    statusSeq.current = seq;
    setStatusText("");
    window.setTimeout(() => {
      if (statusSeq.current === seq) setStatusText(message);
    }, 40);
    window.setTimeout(() => {
      if (statusSeq.current === seq) setStatusText("");
    }, 4000);
  }

  const loaded =
    terms.isSuccess && levels.isSuccess && arms.isSuccess && subjects.isSuccess && members.isSuccess &&
    (!term || (subjectRows.isSuccess && formRows.isSuccess && inUse.isSuccess));
  const loadError = [terms, levels, arms, subjects, members, subjectRows, formRows].find((q) => q.isError)?.error;

  // Classes with students drive the counts, as on the setup checklist.
  const counted = useMemo(() => countedRows(rows, inUse.data?.arms), [rows, inUse.data]);
  const empty = useMemo(() => {
    const ids = new Set(counted.map((row) => row.arm.id));
    return new Set(rows.filter((row) => !ids.has(row.arm.id)).map((row) => row.arm.id));
  }, [rows, counted]);
  // Classes with students first; empty ones follow, marked "No students yet".
  const shownRows = useMemo(
    () => [...counted, ...rows.filter((row) => empty.has(row.arm.id))],
    [counted, rows, empty],
  );
  const noFormTeacher = counted.filter((row) => !formTeacherFor(row, formAssignments));
  const subjectGaps = counted
    .map((row) => ({ row, cov: subjectCoverage(row, subjectList, subjectAssignments) }))
    .filter(({ cov }) => cov.needsWork);
  const listlessLevel = levelList.find(
    (level) => !level.subjects?.length && counted.some((row) => row.level.id === level.id),
  );

  // Once loaded, open on the first unfinished tab unless the address chose one.
  useEffect(() => {
    if (!loaded || tabSettled.current) return;
    tabSettled.current = true;
    if (!noFormTeacher.length && subjectGaps.length) setTab("subjects");
  }, [loaded, noFormTeacher.length, subjectGaps.length]);

  function openClass(armId: string) {
    goTab("subjects");
    setOpenArm(armId);
    focusSoon(`class-${armId}`);
  }

  let nextAction: NextAction<AssignmentsTab> | null = null;
  if (!term) {
    nextAction = {
      tab: "form",
      text: "Set up the school year first: a session and its terms.",
      button: "Go to Academics",
      go: () => router.push("/admin/academics?tab=terms"),
    };
  } else if (!rows.length) {
    nextAction = {
      tab: "form",
      text: "Add classes and their arms first, then come back to give them teachers.",
      button: "Add classes",
      go: () => router.push("/admin/academics?tab=classes"),
    };
  } else if (!teachers.length) {
    nextAction = {
      tab: "form",
      text: "Invite your teachers first, or import them with their classes from a spreadsheet.",
      button: "Invite teachers",
      go: () => router.push("/admin/staff"),
    };
  } else if (canCopyPrevious && previousTerm) {
    nextAction = {
      tab: "form",
      text: `${termLabel(term)} has no teachers yet. Copy them from ${termLabel(previousTerm)}, then change what is different.`,
      button: `Copy from ${previousTerm.name} term`,
      go: () => {
        setTool("copy");
        focusSoon("copy-from");
      },
    };
  } else if (noFormTeacher.length) {
    const first = noFormTeacher[0];
    nextAction = {
      tab: "form",
      text:
        noFormTeacher.length === 1
          ? `${first.label} has no form teacher, so nobody can take its attendance.`
          : `${plural(noFormTeacher.length, "class", "classes")} have no form teacher, so nobody can take their attendance. Start with ${first.label}.`,
      button: `Choose a form teacher for ${first.label}`,
      go: () => {
        goTab("form");
        focusSoon(`form-${first.arm.id}`);
      },
    };
  } else if (listlessLevel) {
    nextAction = {
      tab: "subjects",
      text: `${listlessLevel.name} has no subject list, so this page cannot tell which of its subjects still need a teacher.`,
      button: `Choose subjects for ${listlessLevel.name}`,
      go: () => router.push("/admin/academics?tab=classes"),
    };
  } else if (subjectGaps.length) {
    const { row, cov } = subjectGaps[0];
    const what = cov.missing.length ? shortList(cov.missing.map((s) => s.name)) : "its subjects";
    nextAction = {
      tab: "subjects",
      text:
        subjectGaps.length === 1
          ? `${row.label} still needs teachers for ${what}.`
          : `${plural(subjectGaps.length, "class", "classes")} still need subject teachers. ${row.label} needs ${what}.`,
      button: `Fill in ${row.label}`,
      go: () => openClass(row.arm.id),
    };
  }

  const doneTabs: Record<AssignmentsTab, boolean> | null = loaded && term
    ? { form: counted.length > 0 && !noFormTeacher.length, subjects: counted.length > 0 && !subjectGaps.length }
    : null;
  const copySources = termList.filter((t) => t.id !== term?.id);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Assignments"
        description="Give every class a form teacher and a teacher for each subject it takes, term by term."
      />

      <p
        role="status"
        aria-live="polite"
        aria-atomic="true"
        className={
          statusText
            ? "sticky top-0 z-10 rounded-[var(--radius-nb)] border border-rule bg-paper px-3 py-2 text-sm font-medium text-ink"
            : "sr-only"
        }
      >
        {statusText}
      </p>

      {loadError ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {formatApiError(loadError, "Could not load assignments. Refresh to try again.")}
        </p>
      ) : null}

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="w-full max-w-xs">
          <Label htmlFor="assign-term">Term</Label>
          <Select
            id="assign-term"
            className="min-h-11"
            value={term?.id ?? ""}
            disabled={!termList.length}
            onChange={(e) => {
              setTermId(e.target.value);
              setUrl("term", e.target.value);
              setTool(null);
              setOpenArm(null);
            }}
          >
            {!termList.length ? <option value="">{terms.isLoading ? "Loading…" : "No terms yet"}</option> : null}
            {termList.map((t) => (
              <option key={t.id} value={t.id}>
                {termLabel(t)}
                {t.is_active ? " (current)" : ""}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            size="sm"
            className="min-h-11"
            aria-expanded={tool === "bulk"}
            disabled={!term || !rows.length || !teachers.length}
            onClick={() => {
              setTool(tool === "bulk" ? null : "bulk");
              if (tool !== "bulk") focusSoon("bulk-teacher");
            }}
          >
            One teacher, several classes
          </Button>
          <Button
            variant="secondary"
            size="sm"
            className="min-h-11"
            aria-expanded={tool === "copy"}
            disabled={!term || !copySources.length}
            onClick={() => {
              setTool(tool === "copy" ? null : "copy");
              if (tool !== "copy") focusSoon("copy-from");
            }}
          >
            Copy from another term
          </Button>
          <Link href="/admin/staff/import" className={buttonClass({ variant: "ghost", size: "sm", className: "min-h-11" })}>
            Import from a spreadsheet
          </Link>
        </div>
      </div>

      {term && tool === "bulk" ? (
        <BulkAssignPanel
          term={term}
          rows={shownRows}
          subjects={subjectList}
          assignments={subjectAssignments}
          empty={empty}
          teachers={teachers}
          names={names}
          onClose={() => setTool(null)}
          announce={announce}
        />
      ) : null}
      {term && tool === "copy" ? (
        <CopyTermPanel
          term={term}
          sources={copySources}
          defaultSource={previousTerm?.id}
          onClose={() => setTool(null)}
          announce={announce}
        />
      ) : null}

      {loaded ? (
        <NextStepLine
          action={nextAction}
          doneText={`Every class has a form teacher and a teacher for each of its subjects in ${term ? termLabel(term) : "this term"}.`}
        />
      ) : null}

      {term && rows.length ? (
        <div className="space-y-4">
          <StepTabs
            items={TAB_ITEMS}
            label="Assignments"
            tab={tab}
            onChange={goTab}
            done={doneTabs}
            counts={loaded ? { form: noFormTeacher.length || undefined, subjects: subjectGaps.length || undefined } : undefined}
          />
          <div role="tabpanel" id={`tab-panel-${tab}`} aria-labelledby={`tab-${tab}`}>
            {!loaded ? (
              <p className="text-sm text-ink/70">Loading…</p>
            ) : tab === "form" ? (
              <FormTeachersPanel
                term={term}
                rows={shownRows}
                assignments={formAssignments}
                empty={empty}
                teachers={teachers}
                names={names}
                announce={announce}
              />
            ) : (
              <SubjectTeachersPanel
                term={term}
                rows={shownRows}
                subjects={subjectList}
                assignments={subjectAssignments}
                empty={empty}
                teachers={teachers}
                names={names}
                openArm={openArm}
                setOpenArm={setOpenArm}
                announce={announce}
              />
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
