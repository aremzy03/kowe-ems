"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  type BadgeVariant,
  Button,
  Card,
  CardBody,
  EmptyState,
  Input,
  Label,
  Money,
  PageHeader,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Textarea,
} from "@/components/ui";
import { Modal, Toast, SearchPicker } from "@/components/ui/client";
import { academicsApi, currentTerm } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import {
  financeApi,
  type AdjustmentKind,
  type AdjustmentMethod,
  type AdjustmentStatus,
  type FeeAdjustment,
} from "@/lib/api/finance";
import { useAppSession } from "@/lib/auth/use-app-session";
import { useDebouncedValue } from "@/hooks/use-debounced-value";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

const STATUS_FILTERS: { value: AdjustmentStatus | ""; label: string }[] = [
  { value: "proposed", label: "Waiting for approval" },
  { value: "approved", label: "Approved" },
  { value: "", label: "All" },
];

const STATUS_VARIANT: Record<AdjustmentStatus, BadgeVariant> = {
  proposed: "warning",
  approved: "success",
  rejected: "danger",
  cancelled: "default",
};

type Draft = {
  student: string;
  studentLabel: string;
  kind: AdjustmentKind;
  method: AdjustmentMethod;
  value: string;
  fee: string;
  reason: string;
};

type Decision = { type: "reject" | "remove"; adjustment: FeeAdjustment };

export function DiscountsPanel() {
  const qc = useQueryClient();
  const { role } = useAppSession();
  const isAdmin = role === "admin";
  const financeBase = useFinanceBase();
  const params = useSearchParams();

  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: academicsApi.terms.list });
  const [termId, setTermId] = useState(params.get("term") ?? "");
  useEffect(() => {
    if (!termId && terms.data?.length) setTermId(currentTerm(terms.data)?.id ?? terms.data[0].id);
  }, [termId, terms.data]);
  const [statusFilter, setStatusFilter] = useState<AdjustmentStatus | "">("proposed");

  const list = useQuery({
    queryKey: ["finance", "adjustments", termId, statusFilter],
    queryFn: () => financeApi.adjustments.list({ term: termId, status: statusFilter }),
    enabled: Boolean(termId),
  });
  const fees = useQuery({ queryKey: ["finance", "fee-structures"], queryFn: () => financeApi.feeStructures.list() });
  // Fee name, then class in school order (Nursery to SS3), so Tuition JSS1 sits by Tuition JSS2.
  const termFees = (fees.data ?? [])
    .filter((f) => f.term === termId)
    .sort(
      (a, b) =>
        a.name.localeCompare(b.name) ||
        (a.class_level_order ?? -1) - (b.class_level_order ?? -1) ||
        (a.class_level_name ?? "").localeCompare(b.class_level_name ?? ""),
    );

  const [draft, setDraft] = useState<Draft | null>(null);
  const [studentQuery, setStudentQuery] = useState("");
  const debouncedQuery = useDebouncedValue(studentQuery, 300);
  const students = useQuery({
    queryKey: ["finance", "student-search", termId, debouncedQuery],
    queryFn: () => financeApi.searchStudents({ term: termId, search: debouncedQuery }),
    enabled: Boolean(draft && termId && !draft.student),
  });
  const [decision, setDecision] = useState<Decision | null>(null);
  const [note, setNote] = useState("");
  const [toast, setToast] = useState<string | null>(null);

  // Opened from an invoice ("Add discount"): start the form for that student.
  const prefillStudent = params.get("student");
  const [prefilled, setPrefilled] = useState(false);
  const prefill = useQuery({
    queryKey: ["finance", "student-search", termId, "prefill", prefillStudent],
    queryFn: () => financeApi.searchStudents({ term: termId }),
    enabled: Boolean(prefillStudent && termId && !prefilled),
  });
  useEffect(() => {
    if (prefilled || !prefillStudent || !prefill.data) return;
    const hit = prefill.data.results.find((r) => r.id === prefillStudent);
    setPrefilled(true);
    setDraft({
      student: hit?.id ?? "",
      studentLabel: hit ? `${hit.name} · ${hit.class_name}` : "",
      kind: "discount",
      method: "percent",
      value: "",
      fee: "",
      reason: "",
    });
  }, [prefill.data, prefillStudent, prefilled]);

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["finance"] });
  };

  const create = useMutation({
    mutationFn: (d: Draft) =>
      financeApi.adjustments.create({
        student: d.student,
        term: termId,
        kind: d.kind,
        method: d.method,
        value: d.value,
        fee_structure: d.fee || null,
        reason: d.reason.trim(),
      }),
    onSuccess: (adj) => {
      setDraft(null);
      refresh();
      if (adj.status === "proposed") setStatusFilter("proposed");
      setToast(
        adj.status === "proposed"
          ? `Sent for approval: ${adj.description} for ${adj.student_name}. Admins were emailed.`
          : adj.applied
            ? `Approved: ${adj.description}. ₦${Number(adj.applied.amount).toLocaleString("en-NG")} taken off the invoice.`
            : `Approved: ${adj.description}. It goes on the bill when invoices are generated.`,
      );
    },
  });
  const approve = useMutation({
    mutationFn: (a: FeeAdjustment) => financeApi.adjustments.approve(a.id),
    onSuccess: (adj) => {
      refresh();
      setToast(`Approved ${adj.description} for ${adj.student_name}.`);
    },
  });
  const decide = useMutation({
    mutationFn: (d: Decision) =>
      d.type === "reject"
        ? financeApi.adjustments.reject(d.adjustment.id, note.trim())
        : financeApi.adjustments.remove(d.adjustment.id, note.trim()),
    onSuccess: (adj, d) => {
      setDecision(null);
      refresh();
      setToast(d.type === "reject" ? `Rejected ${adj.description}.` : `Removed ${adj.description}.`);
    },
  });

  const rows = list.data?.results ?? [];
  const valid = Boolean(
    draft &&
      draft.student &&
      Number(draft.value) > 0 &&
      (draft.method === "fixed" || Number(draft.value) <= 100) &&
      draft.reason.trim(),
  );
  const preview = useMemo(() => {
    if (!draft || !(Number(draft.value) > 0)) return null;
    const fee = termFees.find((f) => f.id === draft.fee);
    if (draft.method === "fixed") return null;
    if (!fee) return `${draft.value}% of the class fees on this student's bill`;
    return `${draft.value}% of ${fee.name} = ₦${((Number(fee.amount) * Number(draft.value)) / 100).toLocaleString("en-NG", { minimumFractionDigits: 2 })}`;
  }, [draft, termFees]);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Discounts"
        description={
          isAdmin
            ? "Sibling discounts, scholarships and waivers for single students. Approved ones come off the student's bill; those the bursar proposes wait for you here."
            : "Propose a sibling discount, scholarship or waiver for a student. An admin approves it before it comes off the bill."
        }
        actions={
          <Button
            size="sm"
            disabled={!termId}
            onClick={() => {
              create.reset();
              setStudentQuery("");
              setDraft({ student: "", studentLabel: "", kind: "discount", method: "percent", value: "", fee: "", reason: "" });
            }}
          >
            {isAdmin ? "Add discount" : "Propose discount"}
          </Button>
        }
      />

      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-[14rem]">
          <Label htmlFor="adj-term">Term</Label>
          <Select id="adj-term" value={termId} onChange={(e) => setTermId(e.target.value)}>
            {(terms.data ?? []).map((t) => (
              <option key={t.id} value={t.id}>
                {[t.session_name, t.name].filter(Boolean).join(" · ")} term{t.is_active ? " (current)" : ""}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-wrap gap-1" role="tablist" aria-label="Filter by status">
          {STATUS_FILTERS.map((f) => (
            <Button
              key={f.value || "all"}
              size="sm"
              role="tab"
              aria-selected={statusFilter === f.value}
              variant={statusFilter === f.value ? "secondary" : "ghost"}
              onClick={() => setStatusFilter(f.value)}
            >
              {f.label}
            </Button>
          ))}
        </div>
      </div>

      {list.error ? <p role="alert" className="text-sm text-danger-ink">{formatApiError(list.error, "Could not load discounts")}</p> : null}
      {approve.isError ? <p role="alert" className="text-sm text-danger-ink">{formatApiError(approve.error, "Could not approve")}</p> : null}

      <Card>
        <CardBody className="p-0">
          {list.isLoading ? (
            <p className="p-4 text-sm text-ink/70">Loading…</p>
          ) : rows.length === 0 ? (
            <div className="p-4">
              <EmptyState
                headline={statusFilter === "proposed" ? "Nothing waiting for approval" : "No discounts this term"}
                body={
                  isAdmin
                    ? "Discounts you add are approved at once. The bursar's proposals appear here first."
                    : "Proposals you send appear here until an admin approves or rejects them."
                }
              />
            </div>
          ) : (
            <Table stack>
              <THead>
                <TR>
                  <TH>Student</TH>
                  <TH>Discount</TH>
                  <TH>Reason</TH>
                  <TH>Status</TH>
                  <TH>
                    <span className="sr-only">Actions</span>
                  </TH>
                </TR>
              </THead>
              <TBody>
                {rows.map((a) => {
                  const mineToWithdraw = !isAdmin && a.status === "proposed";
                  return (
                    <TR key={a.id}>
                      <TD>
                        <span className="font-semibold">{a.student_name}</span>
                        <span className="block text-xs text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                          {a.admission_number}
                        </span>
                      </TD>
                      <TD>
                        {a.description}
                        {a.applied ? (
                          <Link
                            href={`${financeBase}/invoices/${a.applied.invoice_id}`}
                            className="block text-xs underline"
                          >
                            <Money amount={Number(a.applied.amount)} /> off the invoice
                          </Link>
                        ) : a.status === "approved" ? (
                          <span className="block text-xs text-ink/70">Goes on the bill when invoices are generated</span>
                        ) : null}
                      </TD>
                      <TD className="max-w-[18rem] text-sm">
                        {a.reason}
                        <span className="block text-xs text-ink/70">
                          {a.proposed_by_name ? `By ${a.proposed_by_name}` : ""}
                          {a.decided_by_name && a.decided_by_name !== a.proposed_by_name
                            ? ` · ${a.status === "rejected" ? "rejected" : "approved"} by ${a.decided_by_name}`
                            : ""}
                          {a.decision_note ? ` · “${a.decision_note}”` : ""}
                        </span>
                      </TD>
                      <TD>
                        <Badge variant={STATUS_VARIANT[a.status]}>{a.status_label}</Badge>
                      </TD>
                      <TD className="whitespace-nowrap text-right">
                        {isAdmin && a.status === "proposed" ? (
                          <>
                            <Button size="sm" disabled={approve.isPending} onClick={() => approve.mutate(a)}>
                              Approve
                            </Button>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setNote("");
                                decide.reset();
                                setDecision({ type: "reject", adjustment: a });
                              }}
                            >
                              Reject
                            </Button>
                          </>
                        ) : null}
                        {(isAdmin && a.status === "approved") || mineToWithdraw ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setNote("");
                              decide.reset();
                              setDecision({ type: "remove", adjustment: a });
                            }}
                          >
                            {mineToWithdraw ? "Withdraw" : "Remove"}
                          </Button>
                        ) : null}
                      </TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
          )}
        </CardBody>
      </Card>

      <Modal
        open={draft !== null}
        onClose={() => !create.isPending && setDraft(null)}
        title={isAdmin ? "Add a discount" : "Propose a discount"}
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setDraft(null)} disabled={create.isPending}>
              Cancel
            </Button>
            <Button size="sm" disabled={!valid || create.isPending} onClick={() => draft && create.mutate(draft)}>
              {create.isPending ? "Saving…" : isAdmin ? "Add and approve" : "Send for approval"}
            </Button>
          </>
        }
      >
        {draft ? (
          <div className="space-y-4 text-sm">
            <div>
              <Label htmlFor="adj-student">Student</Label>
              {draft.student ? (
                <div className="flex items-center justify-between gap-2 rounded-[var(--radius-nb-sm)] border border-ink/30 bg-paper px-3 py-2">
                  <span>{draft.studentLabel}</span>
                  <Button size="sm" variant="ghost" onClick={() => setDraft({ ...draft, student: "", studentLabel: "" })}>
                    Change
                  </Button>
                </div>
              ) : (
                <>
                  <Input
                    id="adj-student"
                    placeholder="Type a name or admission number"
                    value={studentQuery}
                    onChange={(e) => setStudentQuery(e.target.value)}
                    autoComplete="off"
                  />
                  {debouncedQuery ? (
                    <ul className="mt-1 max-h-48 overflow-y-auto rounded-[var(--radius-nb-sm)] border border-ink/25 bg-paper-card">
                      {(students.data?.results ?? []).length === 0 ? (
                        <li className="px-3 py-2 text-ink/70">{students.isFetching ? "Searching…" : "No student in a class this term matches."}</li>
                      ) : (
                        students.data?.results.map((st) => (
                          <li key={st.id}>
                            <button
                              type="button"
                              className="w-full px-3 py-2 text-left hover:bg-ink/[0.05]"
                              onClick={() => setDraft({ ...draft, student: st.id, studentLabel: `${st.name} · ${st.class_name}` })}
                            >
                              {st.name}{" "}
                              <span className="text-xs text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                                {st.admission_number}
                              </span>{" "}
                              <span className="text-xs text-ink/70">· {st.class_name}</span>
                            </button>
                          </li>
                        ))
                      )}
                    </ul>
                  ) : null}
                </>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <Label htmlFor="adj-kind">Type</Label>
                <Select id="adj-kind" value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value as AdjustmentKind })}>
                  <option value="discount">Discount (e.g. sibling)</option>
                  <option value="scholarship">Scholarship</option>
                  <option value="waiver">Waiver (e.g. staff child)</option>
                </Select>
              </div>
              <div>
                <Label htmlFor="adj-fee">Applies to</Label>
                <SearchPicker
                  id="adj-fee"
                  value={draft.fee}
                  onChange={(next) => setDraft({ ...draft, fee: next })}
                  allLabel="All class fees"
                  options={termFees.map((f) => ({
                    id: f.id,
                    label: `${f.name}${f.class_level_name ? ` (${f.class_level_name})` : " (all classes)"}`,
                  }))}
                  placeholder="Type a fee or class, e.g. Tuition JSS1"
                />
              </div>
              <div>
                <Label htmlFor="adj-method">How much</Label>
                <Select
                  id="adj-method"
                  value={draft.method}
                  onChange={(e) => setDraft({ ...draft, method: e.target.value as AdjustmentMethod })}
                >
                  <option value="percent">Percentage</option>
                  <option value="fixed">Fixed amount (₦)</option>
                </Select>
              </div>
              <div>
                <Label htmlFor="adj-value">{draft.method === "percent" ? "Percent" : "Amount (₦)"}</Label>
                <Input
                  id="adj-value"
                  inputMode="decimal"
                  value={draft.value}
                  placeholder={draft.method === "percent" ? "10" : "20000"}
                  onChange={(e) => setDraft({ ...draft, value: e.target.value.replace(/[^0-9.]/g, "") })}
                />
              </div>
            </div>
            {preview ? <p className="text-xs text-ink/70">{preview}</p> : null}
            <div>
              <Label htmlFor="adj-reason">Reason</Label>
              <Textarea
                id="adj-reason"
                rows={2}
                maxLength={300}
                value={draft.reason}
                placeholder="e.g. Second child at the school"
                onChange={(e) => setDraft({ ...draft, reason: e.target.value })}
              />
            </div>
            {create.isError ? <p role="alert" className="text-danger-ink">{formatApiError(create.error, "Could not save")}</p> : null}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={decision !== null}
        onClose={() => !decide.isPending && setDecision(null)}
        title={
          decision?.type === "reject"
            ? "Reject this discount?"
            : decision?.adjustment.status === "proposed"
              ? "Withdraw this proposal?"
              : "Remove this discount?"
        }
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setDecision(null)} disabled={decide.isPending}>
              Keep it
            </Button>
            <Button
              size="sm"
              variant="destructive"
              disabled={!note.trim() || decide.isPending}
              onClick={() => decision && decide.mutate(decision)}
            >
              {decide.isPending
                ? "Saving…"
                : decision?.type === "reject"
                  ? "Reject"
                  : decision?.adjustment.status === "proposed"
                    ? "Withdraw"
                    : "Remove"}
            </Button>
          </>
        }
      >
        {decision ? (
          <div className="space-y-3 text-sm">
            <p className="text-ink/80">
              {decision.adjustment.description} for {decision.adjustment.student_name}.
              {decision.type === "remove" && decision.adjustment.applied
                ? " The amount goes back on the invoice."
                : ""}
            </p>
            <div>
              <Label htmlFor="adj-note">Reason</Label>
              <Textarea id="adj-note" rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
            {decide.isError ? <p role="alert" className="text-danger-ink">{formatApiError(decide.error, "Could not save")}</p> : null}
          </div>
        ) : null}
      </Modal>

      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
