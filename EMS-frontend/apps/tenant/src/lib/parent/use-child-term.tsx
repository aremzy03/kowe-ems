"use client";

import { useState } from "react";
import { Label, Select } from "@/components/ui";
import type { ChildTerm } from "@/lib/api/academics";
import { childTermLabel, useParentChildren } from "@/lib/parent/children";

/**
 * The term a parent page shows for the selected child (item 12f): the
 * current one by default, or any earlier term the child was enrolled in.
 */
export function useChildTerm() {
  const { selected } = useParentChildren();
  const [picked, setPicked] = useState<Record<string, string>>({});
  const terms = selected?.terms ?? [];
  const wanted = selected ? picked[selected.id] : undefined;
  const termId =
    (wanted && terms.some((t) => t.id === wanted) ? wanted : "") ||
    selected?.currentTermId ||
    terms[0]?.id ||
    "";
  const term = terms.find((t) => t.id === termId) ?? null;
  const setTermId = (id: string) => {
    if (selected) setPicked((current) => ({ ...current, [selected.id]: id }));
  };
  return { termId, term, terms, setTermId };
}

export function ChildTermPicker({
  terms,
  value,
  onChange,
}: {
  terms: ChildTerm[];
  value: string;
  onChange: (id: string) => void;
}) {
  if (terms.length < 2) return null;
  return (
    <div className="max-w-xs">
      <Label htmlFor="child-term">Term</Label>
      <Select id="child-term" value={value} onChange={(e) => onChange(e.target.value)}>
        {terms.map((t) => (
          <option key={t.id} value={t.id}>
            {childTermLabel(t)}
            {t.is_active ? " (current)" : ` · ${t.class_name}`}
          </option>
        ))}
      </Select>
    </div>
  );
}
