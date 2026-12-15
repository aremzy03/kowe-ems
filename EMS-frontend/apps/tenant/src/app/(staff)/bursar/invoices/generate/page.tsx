"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Card, CardBody, Label, Money, PageHeader, Select } from "@/components/ui";
import {
  EntitySearchField,
  Modal,
  type EntitySearchOption,
} from "@/components/ui/client";
import { academicsApi, currentTerm, type Session, type Term } from "@/lib/api/academics";
import { financeApi } from "@/lib/api/finance";
import { useFinanceBase } from "@/lib/finance/use-finance-base";
import { formatApiError } from "@/lib/api/errors";

type GenerateResult = {
  created_count?: number;
  skipped_count?: number;
  skipped_student_ids?: string[];
  invoices?: { term_name?: string; session_name?: string; term?: string }[];
};

const ALL_CLASSES = "all";

function termOptionLabel(term: Term, sessions: Session[]) {
  const session =
    term.session_name ||
    sessions.find((s) => s.id === term.session)?.name;
  return session ? `${session} · ${term.name}` : term.name;
}

export default function GenerateInvoicesPage() {
  const financeBase = useFinanceBase();
  const [classLevel, setClassLevel] = useState("");
  const [pickedTerm, setPickedTerm] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [arm, setArm] = useState("");
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  // What the last run billed, frozen so later picks don't relabel it.
  const [resultTarget, setResultTarget] = useState("");

  const classLevels = useQuery({
    queryKey: ["academics", "class-levels"],
    queryFn: () => academicsApi.classLevels.list(),
  });
  const sessions = useQuery({
    queryKey: ["academics", "sessions"],
    queryFn: () => academicsApi.sessions.list(),
  });
  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: () => academicsApi.terms.list(),
  });
  // The current term unless another is picked: billing is almost always "now".
  const term = pickedTerm || currentTerm(terms.data)?.id || "";
  const orderedTerms = useMemo(
    () => [...(terms.data ?? [])].sort((a, b) => (b.start_date ?? "").localeCompare(a.start_date ?? "")),
    [terms.data],
  );
  const arms = useQuery({
    queryKey: ["academics", "arms"],
    queryFn: () => academicsApi.arms.list(),
  });

  const classOptions: EntitySearchOption[] = useMemo(
    () => [
      { id: ALL_CLASSES, label: "All classes" },
      ...(classLevels.data ?? []).map((level) => ({
        id: level.id,
        label: level.name,
      })),
    ],
    [classLevels.data],
  );


  const armOptions: EntitySearchOption[] = useMemo(
    () =>
      (arms.data ?? [])
        .filter((a) => !classLevel || a.class_level === classLevel)
        .map((a) => ({
          id: a.id,
          label: a.name,
          keywords: a.class_level,
        })),
    [arms.data, classLevel],
  );

  const allClasses = classLevel === ALL_CLASSES;

  const className = classOptions.find((o) => o.id === classLevel)?.label ?? "Selected class";
  const armName = armOptions.find((o) => o.id === arm)?.label;
  const targetLabel = armName ? `${className} ${armName} only` : `${className} (all arms)`;

  // Exactly what this run would bill: the same rule Generate uses.
  const preview = useQuery({
    queryKey: ["finance", "unbilled", term, allClasses ? "" : classLevel, allClasses ? "" : arm],
    queryFn: () =>
      financeApi.unbilledFees(term, allClasses ? {} : { class_level: classLevel, arm: arm || undefined }),
    enabled: Boolean(term && classLevel),
  });
  const previewRows = preview.data?.results ?? [];
  const previewStudents = preview.data?.students ?? 0;
  const previewTotal = previewRows.reduce((sum, r) => sum + Number(r.amount) * r.students, 0);
  const nothingToBill = preview.isSuccess && previewRows.length === 0;

  const queryClient = useQueryClient();
  const generate = useMutation({
    mutationFn: () =>
      financeApi.generateInvoices({
        term,
        ...(allClasses ? {} : { class_level: classLevel }),
        ...(arm && !allClasses ? { arm } : {}),
      }) as Promise<GenerateResult>,
    onSuccess: (data) => {
      setConfirming(false);
      // New invoices change balances, the unbilled-fee notice and discounts.
      void queryClient.invalidateQueries({ queryKey: ["finance"] });
      setResult(data ?? {});
      setResultTarget(allClasses ? "Every class" : targetLabel);
      setError(null);
    },
    onError: (err) => {
      setError(formatApiError(err, "Generate failed"));
    },
  });

  const created = result?.created_count ?? 0;
  const skipped = result?.skipped_count ?? 0;
  const sample = result?.invoices?.[0];
  const selectedTerm = (terms.data ?? []).find((t) => t.id === term);
  const pickedTermLabel = selectedTerm ? termOptionLabel(selectedTerm, sessions.data ?? []) : "the selected term";
  const termLabel =
    [sample?.session_name, sample?.term_name].filter(Boolean).join(" · ") || pickedTermLabel;
  const runTarget = allClasses ? "every class" : targetLabel;

  return (
    <div className="mx-auto max-w-lg space-y-6">
      <PageHeader
        title="Generate invoices"
        description="Create invoices for one class, or every class, in a term"
      />
      <Card>
        <CardBody className="space-y-3">
          <div>
            <Label htmlFor="gen-class">Class level</Label>
            <EntitySearchField
              id="gen-class"
              value={classLevel}
              onChange={(id) => {
                setClassLevel(id);
                setArm("");
              }}
              options={classOptions}
              loading={classLevels.isLoading}
              placeholder="Search class level, or all classes…"
              emptyMessage="No class levels found"
            />
          </div>
          <div>
            <Label htmlFor="gen-term">Term</Label>
            <Select id="gen-term" value={term} onChange={(e) => setPickedTerm(e.target.value)}>
              {!term ? <option value="">{terms.isLoading ? "Loading terms…" : "Choose a term"}</option> : null}
              {orderedTerms.map((t) => (
                <option key={t.id} value={t.id}>
                  {termOptionLabel(t, sessions.data ?? [])}
                  {t.is_active ? " (current)" : ""}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="gen-arm">Arm (optional)</Label>
            <EntitySearchField
              id="gen-arm"
              value={arm}
              onChange={setArm}
              options={armOptions}
              loading={arms.isLoading}
              disabled={!classLevel || allClasses}
              placeholder={
                allClasses
                  ? "Not used when generating every class"
                  : classLevel
                    ? "Search arm…"
                    : "Choose a class level first"
              }
              emptyMessage="No arms for this class"
            />
          </div>
          {classLevel && term ? (
            <div className="rounded-[var(--radius-nb-sm)] border border-ink/20 bg-paper p-4 text-sm" aria-live="polite">
              {preview.isLoading ? (
                <p className="text-ink/70">Working out who would be billed…</p>
              ) : preview.isError ? (
                <p role="alert" className="text-danger-ink">
                  {formatApiError(preview.error, "Could not work out who would be billed")}
                </p>
              ) : nothingToBill ? (
                <p>
                  Everyone in {runTarget} already has every fee for {pickedTermLabel}. Generating would
                  create nothing.
                </p>
              ) : (
                <>
                  <p className="font-semibold">
                    This bills {previewStudents} {previewStudents === 1 ? "student" : "students"}{" "}
                    <Money amount={previewTotal} /> in all
                  </p>
                  <ul className="mt-2 space-y-1 text-ink/80">
                    {previewRows.map((r) => (
                      <li key={r.fee_structure_id} className="flex flex-wrap justify-between gap-x-3">
                        <span>
                          {r.name}
                          <span className="text-ink/70"> · {r.class_level_name ?? "all classes"}</span>
                        </span>
                        <span>
                          {r.students} × <Money amount={Number(r.amount)} />
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-2 text-ink/70">Students who already have a fee are not billed for it again.</p>
                </>
              )}
            </div>
          ) : null}
          {error ? (
            <p role="alert" className="text-sm text-danger-ink">
              {error}
            </p>
          ) : null}
          <Button
            disabled={generate.isPending || !classLevel || !term || !preview.isSuccess || nothingToBill}
            onClick={() => {
              setError(null);
              setConfirming(true);
            }}
          >
            Check and generate
          </Button>
          {result ? (
            <div className="space-y-3 rounded-[var(--radius-nb-sm)] border border-ink/20 bg-paper p-4">
              <p
                className="font-medium"
                style={{ fontFamily: "var(--font-heading)" }}
              >
                {created === 0
                  ? "No new invoices created"
                  : `Created ${created} invoice${created === 1 ? "" : "s"}`}
              </p>
              <p className="text-sm text-ink/75">
                {resultTarget} · term {termLabel}
                {skipped > 0
                  ? ` · ${skipped} student${skipped === 1 ? "" : "s"} already had an invoice and were skipped`
                  : null}
                .
              </p>
              <Link
                href={`${financeBase}/invoices`}
                className="nb-interactive inline-flex items-center justify-center gap-2 rounded-[var(--radius-nb)] border-2 border-ink bg-paper-card px-3 py-1.5 text-sm font-semibold text-ink shadow-nb hover:shadow-nb-lg"
                style={{ fontFamily: "var(--font-heading)" }}
              >
                View invoices
              </Link>
            </div>
          ) : null}
        </CardBody>
      </Card>

      <Modal
        open={confirming}
        onClose={() => !generate.isPending && setConfirming(false)}
        title={`Bill ${previewStudents} ${previewStudents === 1 ? "student" : "students"}?`}
        footer={
          <>
            <Button variant="secondary" size="sm" disabled={generate.isPending} onClick={() => setConfirming(false)}>
              Go back
            </Button>
            <Button size="sm" disabled={generate.isPending} onClick={() => generate.mutate()}>
              {generate.isPending ? "Generating…" : "Generate invoices"}
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-sm">
          <p>
            <strong>
              <Money amount={previewTotal} />
            </strong>{" "}
            across {previewStudents} {previewStudents === 1 ? "student" : "students"} in {runTarget}, for{" "}
            {pickedTermLabel}.
          </p>
          <p className="text-ink/80">
            Parents with an account are sent a message about their new invoice. To take an invoice back,
            a school admin has to cancel it.
          </p>
          {error ? (
            <p role="alert" className="text-danger-ink">
              {error}
            </p>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
