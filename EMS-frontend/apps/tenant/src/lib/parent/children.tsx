"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useQuery } from "@tanstack/react-query";
import { academicsApi, type ChildTerm, type Student } from "@/lib/api/academics";
import { useAppSession } from "@/lib/auth/use-app-session";

export type ParentChild = {
  id: string;
  name: string;
  /** Current class, e.g. "JSS1 A" (item 12a); empty when not enrolled. */
  className: string;
  admissionNumber: string;
  formTeacher: string | null;
  /** Terms the child was enrolled in, newest first (item 12f). */
  terms: ChildTerm[];
  currentTermId: string | null;
};

type ParentChildrenContextValue = {
  children: ParentChild[];
  selectedChildId: string | null;
  selectChild: (id: string) => void;
  selected: ParentChild | null;
  isLoading: boolean;
  error: Error | null;
  retry: () => void;
};

const ParentChildrenContext = createContext<ParentChildrenContextValue | null>(
  null,
);

/** The chosen child survives a reload (item 12h). */
const STORAGE_KEY = "kowe.parent.selected-child";

function studentLabel(s: Student): ParentChild {
  const name =
    s.full_name ||
    [s.first_name, s.last_name].filter(Boolean).join(" ") ||
    s.admission_number ||
    s.id;
  return {
    id: s.id,
    name,
    className: s.current_class ?? "",
    admissionNumber: s.admission_number ?? "",
    formTeacher: s.form_teacher ?? null,
    terms: s.enrolled_terms ?? [],
    currentTermId: s.current_term ?? null,
  };
}

/** "JSS1 A · BUILD2-PROBE" */
export function childSubtitle(child: ParentChild): string {
  return [child.className, child.admissionNumber].filter(Boolean).join(" · ");
}

export function childTermLabel(term: ChildTerm): string {
  return [term.session_name, term.name].filter(Boolean).join(" · ");
}

export function ParentChildrenProvider({ children }: { children: ReactNode }) {
  const { role, accessToken, ready } = useAppSession();
  const enabled = ready && role === "parent" && Boolean(accessToken);
  const [selectedChildId, setSelectedChildId] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ["academics", "my-students"],
    queryFn: () => academicsApi.myStudents(),
    enabled,
  });

  const list = useMemo(
    () => (query.data ?? []).map(studentLabel),
    [query.data],
  );

  useEffect(() => {
    if (!list.length) {
      setSelectedChildId(null);
      return;
    }
    if (!selectedChildId || !list.some((c) => c.id === selectedChildId)) {
      let saved: string | null = null;
      try {
        saved = window.localStorage.getItem(STORAGE_KEY);
      } catch {
        saved = null;
      }
      setSelectedChildId(list.some((c) => c.id === saved) ? saved : list[0].id);
    }
  }, [list, selectedChildId]);

  const selectChild = useCallback((id: string) => {
    setSelectedChildId(id);
    try {
      window.localStorage.setItem(STORAGE_KEY, id);
    } catch {
      // Private mode: the choice lasts for this visit only.
    }
  }, []);

  const value = useMemo<ParentChildrenContextValue>(
    () => ({
      children: list,
      selectedChildId,
      selectChild,
      selected: list.find((c) => c.id === selectedChildId) ?? null,
      isLoading: query.isLoading,
      error: query.error,
      retry: () => void query.refetch(),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refetch is stable
    [list, selectedChildId, selectChild, query.isLoading, query.error],
  );

  return (
    <ParentChildrenContext.Provider value={value}>
      {children}
    </ParentChildrenContext.Provider>
  );
}

export function useParentChildren() {
  const ctx = useContext(ParentChildrenContext);
  if (!ctx) {
    throw new Error("useParentChildren must be used within ParentChildrenProvider");
  }
  return ctx;
}
