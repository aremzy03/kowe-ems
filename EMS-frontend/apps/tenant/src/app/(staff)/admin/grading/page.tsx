"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, CardBody, Input, PageHeader, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { assessmentApi } from "@/lib/api/assessment";
import { formatApiError } from "@/lib/api/errors";

type Draft = { key: number; grade: string; min_score: string; remark: string };

let nextKey = 1;
const draftOf = (b: { grade: string; min_score: string; remark: string }): Draft => ({
  key: nextKey++,
  grade: b.grade,
  min_score: b.min_score,
  remark: b.remark,
});

/** Grade bands used on Results and report cards (item 12b). */
export default function GradingScalePage() {
  const qc = useQueryClient();
  const scale = useQuery({ queryKey: ["assessment", "grading-scale"], queryFn: () => assessmentApi.gradingScale() });
  const [rows, setRows] = useState<Draft[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    if (scale.data) setRows(scale.data.bands.map(draftOf));
  }, [scale.data]);

  const save = useMutation({
    mutationFn: (bands: { grade: string; min_score: string; remark: string }[]) => assessmentApi.saveGradingScale(bands),
    onSuccess: (data, bands) => {
      qc.setQueryData(["assessment", "grading-scale"], data);
      setError(null);
      setToast(bands.length ? "Grading scale saved." : "Back to the default A1–F9 scale.");
    },
    onError: (err) => setError(formatApiError(err, "Could not save the scale")),
  });

  const update = (key: number, field: keyof Omit<Draft, "key">, value: string) =>
    setRows((current) => current.map((r) => (r.key === key ? { ...r, [field]: value } : r)));

  function submit() {
    const bands = rows
      .filter((r) => r.grade.trim() || r.min_score.trim())
      .map((r) => ({ grade: r.grade.trim(), min_score: r.min_score.trim(), remark: r.remark.trim() }));
    if (bands.some((b) => !b.grade || b.min_score === "")) {
      setError("Each row needs a grade and a lowest score.");
      return;
    }
    save.mutate(bands);
  }

  return (
    <div className="max-w-3xl space-y-6">
      <PageHeader
        title="Grading scale"
        description="The grade each subject total earns, on the parent Results page and report cards."
      />
      {scale.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
      {scale.data ? (
        <Card>
          <CardBody className="space-y-4">
            <p className="text-sm text-ink/75">
              {scale.data.is_default
                ? "You're using the default WAEC-style scale. Change any row and save to use your own."
                : "Your school's own scale. A total at or above a row's lowest score gets that grade."}
            </p>
            <Table bare>
              <THead>
                <TR>
                  <TH>Grade</TH>
                  <TH>Lowest score</TH>
                  <TH>Covers</TH>
                  <TH>Remark</TH>
                  <TH>
                    <span className="sr-only">Remove</span>
                  </TH>
                </TR>
              </THead>
              <TBody>
                {rows.map((row) => {
                  const saved = scale.data.bands.find((b) => b.grade === row.grade && b.min_score === row.min_score);
                  return (
                    <TR key={row.key}>
                      <TD className="w-24">
                        <Input
                          aria-label="Grade"
                          value={row.grade}
                          maxLength={4}
                          onChange={(e) => update(row.key, "grade", e.target.value)}
                          style={{ fontFamily: "var(--font-mono)" }}
                        />
                      </TD>
                      <TD className="w-32">
                        <Input
                          aria-label={`Lowest score for ${row.grade || "this grade"}`}
                          inputMode="decimal"
                          value={row.min_score}
                          onChange={(e) => update(row.key, "min_score", e.target.value)}
                          style={{ fontFamily: "var(--font-mono)" }}
                        />
                      </TD>
                      <TD className="whitespace-nowrap text-sm text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                        {saved?.range ?? "—"}
                      </TD>
                      <TD>
                        <Input
                          aria-label={`Remark for ${row.grade || "this grade"}`}
                          value={row.remark}
                          maxLength={40}
                          onChange={(e) => update(row.key, "remark", e.target.value)}
                        />
                      </TD>
                      <TD className="text-right">
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => setRows((current) => current.filter((r) => r.key !== row.key))}
                        >
                          Remove
                        </Button>
                      </TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setRows((current) => [...current, draftOf({ grade: "", min_score: "", remark: "" })])}
              >
                Add grade
              </Button>
              <Button size="sm" onClick={submit} disabled={save.isPending || rows.length === 0}>
                {save.isPending ? "Saving…" : "Save scale"}
              </Button>
              {!scale.data.is_default ? (
                <Button size="sm" variant="secondary" disabled={save.isPending} onClick={() => save.mutate([])}>
                  Use the default scale
                </Button>
              ) : null}
            </div>
            <p className="text-xs text-ink/70">
              The lowest grade must start at 0. Changes show on results and report cards straight away,
              including published ones.
            </p>
            {error ? (
              <p role="alert" className="text-sm text-danger-ink">
                {error}
              </p>
            ) : null}
          </CardBody>
        </Card>
      ) : null}
      <Toast open={toast !== null} onClose={() => setToast(null)} message={toast ?? ""} />
    </div>
  );
}
