"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { EntitySearchField, type EntitySearchOption } from "@/components/ui/client";
import { academicsApi, type Student } from "@/lib/api/academics";

const RESULTS = 20;

function studentOption(s: Student): EntitySearchOption {
  const name = s.full_name || [s.first_name, s.last_name].filter(Boolean).join(" ") || "Student";
  const placed = [s.class_level_name, s.arm_name].filter(Boolean).join(" ");
  return {
    id: s.id,
    label: [name, s.admission_number, placed || "Not placed"].filter(Boolean).join(" · "),
    keywords: s.admission_number ?? undefined,
  };
}

/**
 * Type-to-search student picker (pagination D4): asks the server for the
 * first 20 matches on name or admission number, never the whole school.
 */
export function StudentSearchField({
  id,
  value,
  onChange,
  disabled,
  placeholder = "Name or admission number",
  selectedLabel,
}: {
  id?: string;
  /** Label for a ``value`` set from outside (e.g. a link) before any search. */
  selectedLabel?: string;
  value: string;
  onChange: (id: string, student: Student | null) => void;
  disabled?: boolean;
  placeholder?: string;
}) {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<Student | null>(null);
  const results = useQuery({
    queryKey: ["academics", "students", "search", query],
    queryFn: () => academicsApi.students.page({ search: query, page_size: RESULTS }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  const rows = useMemo(() => results.data?.results ?? [], [results.data]);
  const options = useMemo(() => {
    const list = rows.map(studentOption);
    if (picked && picked.id === value && !list.some((o) => o.id === picked.id)) {
      list.unshift(studentOption(picked));
    } else if (value && selectedLabel && !list.some((o) => o.id === value)) {
      list.unshift({ id: value, label: selectedLabel });
    }
    return list;
  }, [rows, picked, value, selectedLabel]);

  return (
    <EntitySearchField
      id={id}
      value={value}
      options={options}
      disabled={disabled}
      loading={results.isLoading}
      placeholder={placeholder}
      emptyMessage={query ? "No student matches" : "No students yet"}
      maxResults={RESULTS}
      onQueryChange={setQuery}
      onChange={(next) => {
        const student = next ? (rows.find((s) => s.id === next) ?? picked) : null;
        setPicked(student);
        onChange(next, student);
      }}
    />
  );
}
