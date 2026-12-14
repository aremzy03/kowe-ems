"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { EntitySearchField, type EntitySearchOption } from "@/components/ui/client";
import { academicsApi, type Student } from "@/lib/api/academics";
import { financeApi } from "@/lib/api/finance";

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

type StudentSource = "academics" | "finance";

async function searchStudents(source: StudentSource, search: string): Promise<EntitySearchOption[]> {
  if (source === "academics") {
    const page = await academicsApi.students.page({ search, page_size: RESULTS });
    return page.results.map(studentOption);
  }
  const { results } = await financeApi.searchStudents({ search, all_terms: "1" });
  return results.map((s) => ({
    id: s.id,
    label: [s.name, s.admission_number, s.class_name || "Not placed"].filter(Boolean).join(" · "),
    keywords: s.admission_number,
  }));
}

/**
 * Type-to-search student picker (pagination D4): asks the server for the
 * first 20 matches on name or admission number, never the whole school.
 *
 * The students API is admin only, so screens a bursar can open must pass
 * ``source="finance"``.
 */
export function StudentSearchField({
  id,
  value,
  onChange,
  disabled,
  source = "academics",
  placeholder = "Name or admission number",
  selectedLabel,
}: {
  id?: string;
  /** Label for a ``value`` set from outside (e.g. a link) before any search. */
  selectedLabel?: string;
  value: string;
  onChange: (id: string) => void;
  disabled?: boolean;
  source?: StudentSource;
  placeholder?: string;
}) {
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<EntitySearchOption | null>(null);
  const results = useQuery({
    queryKey: ["academics", "students", "search", source, query],
    queryFn: () => searchStudents(source, query),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  const rows = useMemo(() => results.data ?? [], [results.data]);
  const options = useMemo(() => {
    const list = [...rows];
    if (picked && picked.id === value && !list.some((o) => o.id === picked.id)) {
      list.unshift(picked);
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
        setPicked(next ? (rows.find((s) => s.id === next) ?? picked) : null);
        onChange(next);
      }}
    />
  );
}
