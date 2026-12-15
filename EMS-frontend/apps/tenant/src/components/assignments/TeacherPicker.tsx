"use client";

import { EntitySearchField, type EntitySearchOption } from "@/components/ui/entity-search-field";

export type TeacherOption = { id: string; name: string; email: string };

/**
 * Type-to-search teacher field: a school can have dozens of teachers, too
 * many to scroll through in a dropdown. Matches name or email.
 */
export function TeacherPicker({
  id,
  value,
  onChange,
  teachers,
  currentName,
  placeholder = "Type a teacher's name",
  clearLabel,
  clearAriaLabel,
  disabled,
  className,
}: {
  id: string;
  value: string;
  onChange: (teacher: string) => void;
  teachers: TeacherOption[];
  /** Name for a ``value`` no longer among ``teachers`` (someone who has left). */
  currentName?: string;
  placeholder?: string;
  /** Text of the button that empties the field; leave out to hide it. */
  clearLabel?: string;
  clearAriaLabel?: string;
  disabled?: boolean;
  className?: string;
}) {
  const options: EntitySearchOption[] = teachers.map((t) => ({ id: t.id, label: t.name, keywords: t.email }));
  if (value && !teachers.some((t) => t.id === value)) {
    options.unshift({ id: value, label: currentName ?? "A former teacher" });
  }
  return (
    <EntitySearchField
      id={id}
      value={value}
      onChange={onChange}
      options={options}
      placeholder={placeholder}
      disabled={disabled}
      className={className}
      debounceMs={0}
      maxResults={8}
      allowClear={Boolean(clearLabel)}
      clearLabel={clearLabel}
      clearAriaLabel={clearAriaLabel}
      emptyMessage="No teacher matches. Check the spelling, or invite them on the Staff page."
    />
  );
}
