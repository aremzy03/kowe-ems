import type {
  Arm,
  ClassLevel,
  ClassSubjectAssignment,
  ClassTeacherAssignment,
  Subject,
  Term,
} from "@/lib/api/academics";
import type { SchoolMembership } from "@/lib/api/memberships";

/** One arm, labelled the way people say it: "JSS1 A". */
export type ClassRow = { arm: Arm; level: ClassLevel; label: string };

/** Every arm, Nursery 1 first, then by arm name. */
export function classRows(levels: readonly ClassLevel[], arms: readonly Arm[]): ClassRow[] {
  const out: ClassRow[] = [];
  for (const level of levels) {
    const own = arms
      .filter((arm) => arm.class_level === level.id)
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    for (const arm of own) out.push({ arm, level, label: `${level.name} ${arm.name}` });
  }
  return out;
}

/**
 * The classes that count this term: those with students, or every class
 * while none has students yet (a school setting up before enrolment).
 */
export function countedRows(rows: ClassRow[], inUse: readonly string[] | undefined): ClassRow[] {
  if (!inUse?.length) return rows;
  const ids = new Set(inUse);
  return rows.filter((row) => ids.has(row.arm.id));
}

/** Terms in the order they run: by start date, then name. */
export function termsInOrder(terms: readonly Term[]): Term[] {
  return [...terms].sort(
    (a, b) =>
      (a.start_date ?? "").localeCompare(b.start_date ?? "") ||
      a.name.localeCompare(b.name, undefined, { numeric: true }),
  );
}

export function termLabel(term: Term) {
  return term.session_name ? `${term.session_name} · ${term.name} term` : `${term.name} term`;
}

/**
 * Teacher names keyed by user id. Two teachers with the same name get their
 * email added, so a picker never shows two identical choices.
 */
export function teacherNames(members: readonly SchoolMembership[]): Map<string, string> {
  const base = (m: SchoolMembership) => [m.first_name, m.last_name].filter(Boolean).join(" ").trim() || m.email;
  const seen = new Map<string, number>();
  for (const m of members) seen.set(base(m), (seen.get(base(m)) ?? 0) + 1);
  return new Map(
    members.map((m) => [m.user, (seen.get(base(m)) ?? 0) > 1 ? `${base(m)} (${m.email})` : base(m)]),
  );
}

export function teacherName(names: Map<string, string>, id: string, email?: string) {
  return names.get(id) ?? email ?? "A former teacher";
}

/** The subjects a class is expected to have teachers for, alphabetically. */
export function subjectsFor(level: ClassLevel, subjects: readonly Subject[]): Subject[] {
  const listed = new Set(level.subjects ?? []);
  return subjects.filter((s) => listed.has(s.id)).sort((a, b) => a.name.localeCompare(b.name));
}

export type SubjectCoverage = {
  /** The class has a subject list on the academics page. */
  hasList: boolean;
  /** Subjects on the list with no teacher this term. */
  missing: Subject[];
  /** How many listed subjects have a teacher. */
  taught: number;
  total: number;
  /** Needs attention: a listed subject without a teacher, or no list and no teacher at all. */
  needsWork: boolean;
};

/** Mirrors the API's ``academics.coverage.subject_gaps`` for one arm. */
export function subjectCoverage(
  row: ClassRow,
  subjects: readonly Subject[],
  assignments: readonly ClassSubjectAssignment[],
): SubjectCoverage {
  const listed = subjectsFor(row.level, subjects);
  const taughtIds = new Set(assignments.filter((a) => a.arm === row.arm.id).map((a) => a.subject));
  if (!listed.length) {
    return { hasList: false, missing: [], taught: taughtIds.size, total: 0, needsWork: taughtIds.size === 0 };
  }
  const missing = listed.filter((s) => !taughtIds.has(s.id));
  return {
    hasList: true,
    missing,
    taught: listed.length - missing.length,
    total: listed.length,
    needsWork: missing.length > 0,
  };
}

export function formTeacherFor(row: ClassRow, assignments: readonly ClassTeacherAssignment[]) {
  return assignments.find((a) => a.arm === row.arm.id);
}

/** "English, Maths and 3 more" */
export function shortList(names: string[], max = 3) {
  if (names.length <= max) {
    return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0] ?? "";
  }
  return `${names.slice(0, max).join(", ")} and ${names.length - max} more`;
}

export function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}
