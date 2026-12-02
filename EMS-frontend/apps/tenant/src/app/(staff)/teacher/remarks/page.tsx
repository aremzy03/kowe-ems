"use client";

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  Label,
  PageHeader,
  Textarea,
} from "@/components/ui";
import {
  EntitySearchField,
  Toast,
  type EntitySearchOption,
} from "@/components/ui/client";
import {
  academicsApi,
  currentTerm,
  type Session,
  type Term,
} from "@/lib/api/academics";
import { assessmentApi } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";

const REMARK_MAX = 5000;

function termOptionLabel(term: Term, sessions: Session[]) {
  const session =
    term.session_name ||
    sessions.find((s) => s.id === term.session)?.name;
  return session ? `${session} · ${term.name}` : term.name;
}

export default function TeacherRemarksPage() {
  const queryClient = useQueryClient();
  const [pickedTerm, setPickedTerm] = useState("");
  const [student, setStudent] = useState("");
  const [remark, setRemark] = useState("");
  const [toastOpen, setToastOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sessions = useQuery({
    queryKey: ["academics", "sessions"],
    queryFn: () => academicsApi.sessions.list(),
  });
  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  const term = pickedTerm || currentTerm(terms.data)?.id || "";

  const roster = useQuery({
    queryKey: ["assessment", "remark-roster", term],
    queryFn: () => assessmentApi.remarkRoster(term),
    enabled: Boolean(term),
  });
  const rows = useMemo(() => roster.data?.results ?? [], [roster.data]);
  const row = rows.find((r) => r.student === student);

  const termOptions: EntitySearchOption[] = useMemo(
    () =>
      (terms.data ?? []).map((t) => ({
        id: t.id,
        label: termOptionLabel(t, sessions.data ?? []),
        keywords: t.name,
      })),
    [terms.data, sessions.data],
  );

  const studentOptions: EntitySearchOption[] = useMemo(
    () =>
      rows.map((r) => ({
        id: r.student,
        label: `${r.student_name} · ${r.class_name}${r.teacher_remark ? " ✓" : ""}`,
        keywords: `${r.admission_number} ${r.class_name}`,
      })),
    [rows],
  );

  const classNames = [...new Set(rows.map((r) => r.class_name))];
  const written = rows.filter((r) => r.teacher_remark.trim()).length;

  function chooseStudent(id: string) {
    setStudent(id);
    setError(null);
    setRemark(rows.find((r) => r.student === id)?.teacher_remark ?? "");
  }

  const save = useMutation({
    mutationFn: () =>
      assessmentApi.remarks({ student, term, teacher_remark: remark.trim() }),
    onSuccess: () => {
      setToastOpen(true);
      setError(null);
      void queryClient.invalidateQueries({
        queryKey: ["assessment", "remark-roster", term],
      });
    },
    onError: (err) => setError(formatApiError(err, "Could not save the remark")),
  });

  const unchanged = row ? remark.trim() === row.teacher_remark.trim() : true;
  const tooLong = remark.length > REMARK_MAX;
  const noFormClass = Boolean(term) && roster.isSuccess && rows.length === 0;

  return (
    <div className="mx-auto max-w-lg space-y-6">
      <PageHeader
        title="Remarks"
        description="The class teacher's remark on each report card in your form class"
      />
      <Card>
        <CardBody className="space-y-3">
          <div>
            <Label htmlFor="remark-term">Term</Label>
            <EntitySearchField
              id="remark-term"
              value={term}
              onChange={(id) => {
                setPickedTerm(id);
                chooseStudent("");
              }}
              options={termOptions}
              loading={terms.isLoading || sessions.isLoading}
              placeholder="Search session · term…"
            />
          </div>

          {noFormClass ? (
            <EmptyState
              headline="No form class this term"
              body="Only a class's form teacher writes the report-card remark. Ask a school admin to make you form teacher of a class if this is yours."
            />
          ) : (
            <>
              {classNames.length ? (
                <p className="text-sm text-ink/70">
                  Form class: {classNames.join(", ")} · {written} of {rows.length}{" "}
                  remarks written
                </p>
              ) : null}
              <div>
                <Label htmlFor="remark-student">Student</Label>
                <EntitySearchField
                  id="remark-student"
                  value={student}
                  onChange={chooseStudent}
                  options={studentOptions}
                  loading={Boolean(term) && roster.isLoading}
                  disabled={!term}
                  placeholder={
                    term ? "Search student name or admission no…" : "Choose a term first"
                  }
                  emptyMessage={term ? "No matching student" : "Choose a term first"}
                />
              </div>
              {roster.isError ? (
                <p className="text-sm text-danger">
                  {formatApiError(roster.error, "Could not load your form class")}
                </p>
              ) : null}

              {row && !row.has_summary ? (
                <p className="rounded-md border-2 border-ink bg-wash-warning p-3 text-sm">
                  Results for {row.class_name} haven&apos;t been computed yet. Ask a
                  school admin to recompute the class on the Results page, then
                  write the remark.
                </p>
              ) : null}
              {row?.is_published && !row.can_edit ? (
                <p className="rounded-md border-2 border-ink bg-wash-info p-3 text-sm">
                  <Badge variant="info" className="mr-2">
                    Published
                  </Badge>
                  Results are published, so the remark is locked. A school admin
                  must unpublish the class to change it.
                </p>
              ) : null}

              <div>
                <Label htmlFor="remark-text">Remark</Label>
                <Textarea
                  id="remark-text"
                  value={remark}
                  onChange={(e) => setRemark(e.target.value)}
                  disabled={!row?.can_edit}
                  aria-invalid={tooLong || undefined}
                  placeholder={
                    row ? "Write a short class teacher's remark…" : "Choose a student first"
                  }
                />
                {tooLong ? (
                  <p className="mt-1 text-xs text-danger">
                    Keep it under {REMARK_MAX.toLocaleString()} characters.
                  </p>
                ) : null}
              </div>
              {error ? <p className="text-sm text-danger">{error}</p> : null}
              <Button
                disabled={
                  save.isPending ||
                  !row?.can_edit ||
                  !remark.trim() ||
                  unchanged ||
                  tooLong
                }
                onClick={() => save.mutate()}
              >
                {save.isPending
                  ? "Saving…"
                  : row?.teacher_remark
                    ? "Update remark"
                    : "Save remark"}
              </Button>
            </>
          )}
        </CardBody>
      </Card>
      <Toast
        open={toastOpen}
        onClose={() => setToastOpen(false)}
        message="Remark saved."
      />
    </div>
  );
}
