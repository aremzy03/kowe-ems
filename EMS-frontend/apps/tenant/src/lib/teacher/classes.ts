import type { ClassSubjectAssignment, ClassTeacherAssignment } from "@/lib/api/academics";

export type TeacherClass = {
  key: string;
  class_level: string;
  arm: string;
  term: string;
  class_name: string;
  term_name: string;
  /** Subjects this teacher teaches in the class (empty for form-only). */
  subjects: { id: string; name: string }[];
  isFormClass: boolean;
};

/**
 * The classes a teacher can open: every class/arm/term they teach a subject
 * in or are form teacher of, newest term first (item 11b).
 */
export function teacherClasses(
  assignments: ClassSubjectAssignment[] = [],
  formClasses: ClassTeacherAssignment[] = [],
): TeacherClass[] {
  const byKey = new Map<string, TeacherClass>();
  const order: string[] = [];
  const ensure = (row: ClassSubjectAssignment | ClassTeacherAssignment) => {
    const key = `${row.class_level}:${row.arm}:${row.term}`;
    let entry = byKey.get(key);
    if (!entry) {
      entry = {
        key,
        class_level: row.class_level,
        arm: row.arm,
        term: row.term,
        class_name: [row.class_level_name, row.arm_name].filter(Boolean).join(" ") || "Class",
        term_name: row.term_name ?? "",
        subjects: [],
        isFormClass: false,
      };
      byKey.set(key, entry);
      order.push(key);
    }
    return entry;
  };
  for (const a of assignments) {
    const entry = ensure(a);
    if (!entry.subjects.some((s) => s.id === a.subject)) {
      entry.subjects.push({ id: a.subject, name: a.subject_name || a.subject_code || "Subject" });
    }
  }
  for (const f of formClasses) ensure(f).isFormClass = true;
  // API lists oldest term first; show the newest first.
  const terms = [...new Set(order.map((k) => byKey.get(k)!.term))].reverse();
  return terms.flatMap((term) =>
    order
      .map((k) => byKey.get(k)!)
      .filter((c) => c.term === term)
      .sort((a, b) => a.class_name.localeCompare(b.class_name)),
  );
}

export function teacherClassLabel(c: TeacherClass): string {
  const role = c.isFormClass ? "form class" : c.subjects.map((s) => s.name).join(", ");
  return [c.class_name, c.term_name, role].filter(Boolean).join(" · ");
}
