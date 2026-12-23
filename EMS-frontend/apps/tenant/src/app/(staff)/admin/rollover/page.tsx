"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  Input,
  Label,
  PageHeader,
  Select,
} from "@/components/ui";
import { Modal, SearchPicker } from "@/components/ui/client";
import {
  academicsApi,
  currentTerm,
  rolloverApi,
  type RolloverAction,
  type RolloverPlan,
  type RolloverRequest,
  type Term,
} from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { matchesSearch } from "@/lib/matches-search";

type MapState = Record<string, { to: string | null; arm_map: Record<string, string> }>;

const GRADUATE = "__graduate__";

function termLabel(t: Term) {
  return `${t.session_name ?? ""} · ${t.name} term`.trim();
}

const OUTCOME_BADGE: Record<string, { label: string; variant: "success" | "warning" | "danger" | "info" | "default" }> = {
  enroll: { label: "Enrol", variant: "success" },
  already_enrolled: { label: "Already enrolled", variant: "default" },
  graduate: { label: "Graduates", variant: "info" },
  withdraw: { label: "Withdraws", variant: "warning" },
  conflict: { label: "Needs arm", variant: "danger" },
};

export default function RolloverPage() {
  const queryClient = useQueryClient();
  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: () => academicsApi.terms.list() });
  const classes = useQuery({ queryKey: ["academics", "class-levels"], queryFn: () => academicsApi.classLevels.list() });
  const arms = useQuery({ queryKey: ["academics", "arms"], queryFn: () => academicsApi.arms.list() });

  const sortedTerms = useMemo(
    () => [...(terms.data ?? [])].sort((a, b) => (a.start_date ?? "").localeCompare(b.start_date ?? "")),
    [terms.data],
  );

  const [sourceId, setSourceId] = useState("");
  const [targetId, setTargetId] = useState("");
  const [classMap, setClassMap] = useState<MapState>({});
  // Classes whose destination the admin chose (vs. the API's suggestion).
  const [touched, setTouched] = useState<Record<string, true>>({});
  const [suggested, setSuggested] = useState<Record<string, true>>({});
  const [actions, setActions] = useState<Record<string, RolloverAction>>({});
  const [options, setOptions] = useState({
    copy_subject_assignments: true,
    copy_form_teachers: true,
    copy_assessment_schemes: true,
    copy_timetable: true,
    make_target_current: true,
  });
  const [filter, setFilter] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [result, setResult] = useState<RolloverPlan | null>(null);

  // Default: from the current term to the next one.
  useEffect(() => {
    if (sourceId || !sortedTerms.length) return;
    const cur = currentTerm(sortedTerms) ?? sortedTerms[sortedTerms.length - 1];
    const idx = sortedTerms.findIndex((t) => t.id === cur.id);
    setSourceId(cur.id);
    if (sortedTerms[idx + 1]) setTargetId(sortedTerms[idx + 1].id);
  }, [sortedTerms, sourceId]);

  // New terms → start the plan over.
  useEffect(() => {
    setClassMap({});
    setTouched({});
    setSuggested({});
    setActions({});
    setResult(null);
  }, [sourceId, targetId]);

  const body: RolloverRequest | null =
    sourceId && targetId
      ? {
          source_term: sourceId,
          target_term: targetId,
          class_map: Object.keys(classMap).length
            ? Object.entries(classMap).map(([from, v]) => ({ from, to: v.to, arm_map: v.arm_map }))
            : undefined,
          student_actions: Object.keys(actions).length ? actions : undefined,
          ...options,
          dry_run: true,
        }
      : null;

  const preview = useQuery({
    queryKey: ["academics", "rollover-preview", body],
    queryFn: () => rolloverApi.run(body as RolloverRequest),
    enabled: Boolean(body) && sourceId !== targetId,
    placeholderData: keepPreviousData,
    retry: false,
  });
  const plan = preview.data;

  // Adopt the API's suggested class mapping for classes the admin has not set.
  useEffect(() => {
    if (!plan || plan.mode !== "promotion") return;
    const missing = plan.classes.filter((c) => !(c.from_class in classMap));
    if (!missing.length) return;
    setClassMap((prev) => {
      const next = { ...prev };
      for (const c of missing) next[c.from_class] = { to: c.to_class, arm_map: {} };
      return next;
    });
    setSuggested((prev) => {
      const next = { ...prev };
      for (const c of missing) if (c.suggested) next[c.from_class] = true;
      return next;
    });
  }, [plan, classMap]);

  const run = useMutation({
    mutationFn: () => rolloverApi.run({ ...(body as RolloverRequest), dry_run: false }),
    onSuccess: (data) => {
      setConfirmOpen(false);
      setResult(data);
      void queryClient.invalidateQueries({ queryKey: ["academics"] });
    },
  });

  const armsFor = (classId: string | null) =>
    (arms.data ?? []).filter((a) => a.class_level === classId).sort((a, b) => a.name.localeCompare(b.name));

  const isPromotion = plan?.mode === "promotion";
  const promoteLabel = isPromotion ? "Promote" : "Continue";
  const students = (plan?.students ?? []).filter((s) =>
    matchesSearch(`${s.name} ${s.admission_number}`, filter),
  );
  const byClass = new Map<string, typeof students>();
  for (const s of students) {
    const key = `${s.from_class_name}`;
    byClass.set(key, [...(byClass.get(key) ?? []), s]);
  }

  const canRun =
    plan && !preview.isFetching && !preview.isError && plan.totals.conflict === 0 &&
    plan.totals.enroll + plan.totals.graduate + plan.totals.withdraw > 0;

  if (result) {
    return (
      <div className="space-y-6">
        <PageHeader title="Rollover & promotion" description="Done." />
        <Card>
          <CardBody className="space-y-3">
            <p className="text-lg font-semibold" style={{ fontFamily: "var(--font-heading)" }}>
              {result.mode === "promotion" ? "Promotion complete" : "Rollover complete"} →{" "}
              {result.target_term.session} · {result.target_term.name} term
            </p>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              <li>{result.totals.enroll} students enrolled</li>
              {result.totals.graduate ? <li>{result.totals.graduate} graduated</li> : null}
              {result.totals.withdraw ? <li>{result.totals.withdraw} withdrawn</li> : null}
              {result.totals.already_enrolled ? (
                <li>{result.totals.already_enrolled} were already enrolled and left as they were</li>
              ) : null}
              <li>
                Copied {result.copies.subject_assignments} subject-teacher assignments,{" "}
                {result.copies.form_teachers} form teachers and {result.copies.assessment_schemes}{" "}
                assessment schemes
              </li>
              {result.copies.timetable_lessons ? (
                <li>
                  Copied the timetable
                  {result.timetable_skipped?.length
                    ? `, except ${result.timetable_skipped.length} lessons with no teacher or a clash in the new term (see Timetable)`
                    : ""}
                </li>
              ) : null}
              {result.make_target_current ? <li>The new term is now the current term</li> : null}
            </ul>
            <div className="flex flex-wrap gap-2 pt-2">
              <Link href="/admin/enrollment">
                <Button variant="secondary" size="sm">Review enrollment</Button>
              </Link>
              <Link href="/admin/assignments">
                <Button variant="secondary" size="sm">Review assignments</Button>
              </Link>
              <Link href="/admin/fees">
                <Button variant="secondary" size="sm">Set fees for the new term</Button>
              </Link>
            </div>
          </CardBody>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Rollover & promotion"
        description="Move every student into the next term in one step. Within a session, students continue in their class. Into a new session, classes move up and the final class graduates."
      />

      <Card>
        <CardHeader>
          <CardTitle>1. Terms</CardTitle>
        </CardHeader>
        <CardBody className="space-y-3">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="ro-from">From</Label>
              <Select id="ro-from" value={sourceId} onChange={(e) => setSourceId(e.target.value)}>
                <option value="">Choose term</option>
                {sortedTerms.map((t) => (
                  <option key={t.id} value={t.id}>
                    {termLabel(t)}{t.is_active ? " (current)" : ""}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <Label htmlFor="ro-to">Into</Label>
              <Select id="ro-to" value={targetId} onChange={(e) => setTargetId(e.target.value)}>
                <option value="">Choose term</option>
                {sortedTerms.map((t) => (
                  <option key={t.id} value={t.id} disabled={t.id === sourceId}>
                    {termLabel(t)}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          {!sortedTerms.length && terms.isSuccess ? (
            <p className="text-sm text-ink/70">
              Add the next term (or next session) under <Link href="/admin/academics" className="underline">Academics</Link> first.
            </p>
          ) : null}
          {plan ? (
            <p className="text-sm">
              <Badge variant={isPromotion ? "info" : "default"}>
                {isPromotion ? "Promotion" : "Term rollover"}
              </Badge>{" "}
              <span className="text-ink/75">
                {isPromotion
                  ? "Into a new session: choose where each class goes below."
                  : "Same session: every student continues in the same class and arm."}
              </span>
            </p>
          ) : null}
          {preview.isError ? (
            <p className="text-sm text-danger-ink">{formatApiError(preview.error, "Could not build the plan")}</p>
          ) : null}
        </CardBody>
      </Card>

      {plan && isPromotion ? (
        <Card>
          <CardHeader>
            <CardTitle>2. Where each class goes</CardTitle>
          </CardHeader>
          <CardBody className="space-y-3">
            <p className="text-sm text-ink/70">
              Suggested from class names (JSS1 → JSS2 … the last class graduates). Check each one.
            </p>
            <div className="divide-y divide-rule">
              {plan.classes.map((c) => {
                const state = classMap[c.from_class];
                const dest = state ? state.to : c.to_class;
                const destArms = armsFor(dest);
                const needsArm = c.arms.filter(
                  (a) => dest && dest !== c.from_class && !destArms.some((d) => d.name.toLowerCase() === a.from_arm_name.toLowerCase()),
                );
                return (
                  <div key={c.from_class} className="space-y-2 py-3">
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                      <p className="min-w-[10rem] font-semibold">
                        {c.from_class_name}{" "}
                        <span className="text-sm font-normal text-ink/70">({c.students} students)</span>
                      </p>
                      <span className="hidden text-ink/70 sm:inline">→</span>
                      <SearchPicker
                        id={`rollover-dest-${c.from_class}`}
                        ariaLabel={`Destination for ${c.from_class_name}`}
                        className="sm:max-w-xs"
                        value={dest ?? GRADUATE}
                        onChange={(next) => {
                          setTouched((prev) => ({ ...prev, [c.from_class]: true }));
                          setClassMap((prev) => ({
                            ...prev,
                            [c.from_class]: {
                              to: next === GRADUATE ? null : next,
                              arm_map: {},
                            },
                          }));
                        }}
                        options={[
                          { id: GRADUATE, label: "Graduate (leaves the school)", keywords: "leave finish" },
                          ...(classes.data ?? []).map((cl) => ({
                            id: cl.id,
                            label: `${cl.name}${cl.id === c.from_class ? " (stay)" : ""}`,
                          })),
                        ]}
                        placeholder="Type a class, e.g. JSS1"
                      />
                      {suggested[c.from_class] && !touched[c.from_class] ? (
                        <span className="text-xs text-ink/70">suggested — check</span>
                      ) : null}
                    </div>
                    {needsArm.map((a) => (
                      <div key={a.from_arm} className="flex flex-col gap-2 pl-4 text-sm sm:flex-row sm:items-center">
                        <span className="min-w-[10rem] text-danger-ink">
                          Arm {a.from_arm_name} ({a.students}) has no match
                        </span>
                        <span className="hidden text-ink/70 sm:inline">→</span>
                        <Select
                          aria-label={`Arm for ${c.from_class_name} ${a.from_arm_name}`}
                          className="sm:max-w-xs"
                          value={state?.arm_map[a.from_arm] ?? ""}
                          onChange={(e) =>
                            setClassMap((prev) => ({
                              ...prev,
                              [c.from_class]: {
                                to: dest,
                                arm_map: { ...(prev[c.from_class]?.arm_map ?? {}), [a.from_arm]: e.target.value },
                              },
                            }))
                          }
                        >
                          <option value="">Choose an arm</option>
                          {destArms.map((d) => (
                            <option key={d.id} value={d.id}>
                              Arm {d.name}
                            </option>
                          ))}
                        </Select>
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          </CardBody>
        </Card>
      ) : null}

      {plan ? (
        <Card>
          <CardHeader>
            <CardTitle>{isPromotion ? "3" : "2"}. Students</CardTitle>
          </CardHeader>
          <CardBody className="space-y-3">
            <p className="text-sm text-ink/70">
              Everyone gets “{promoteLabel}”. Change only the exceptions: students repeating the
              class, leaving the school, or finishing early.
            </p>
            <Input
              placeholder="Search name or admission number"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              className="sm:max-w-sm"
            />
            {[...byClass.entries()].map(([className, rows]) => (
              <div key={className} className="space-y-1">
                <p className="pt-2 text-sm font-semibold" style={{ fontFamily: "var(--font-heading)" }}>
                  {className}
                </p>
                <ul className="divide-y divide-rule rounded-[var(--radius-nb-sm)] border border-ink/20">
                  {rows.map((s) => {
                    const badge = OUTCOME_BADGE[s.outcome];
                    return (
                      <li key={s.student} className="flex flex-col gap-2 px-3 py-2 text-sm sm:flex-row sm:items-center sm:justify-between">
                        <div className="min-w-0">
                          <p className="font-medium">{s.name}</p>
                          <p className="text-xs text-ink/70">
                            <span style={{ fontFamily: "var(--font-mono)" }}>{s.admission_number}</span> ·{" "}
                            {s.from_class_name} {s.from_arm_name}
                            {s.to_class_name ? ` → ${s.to_class_name} ${s.to_arm_name ?? "?"}` : ""}
                          </p>
                          {s.detail ? <p className="text-xs text-ink/70">{s.detail}</p> : null}
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <Badge variant={badge.variant}>{badge.label}</Badge>
                          <Select
                            aria-label={`Action for ${s.name}`}
                            value={actions[s.student] ?? "promote"}
                            onChange={(e) => {
                              const value = e.target.value as RolloverAction;
                              setActions((prev) => {
                                const next = { ...prev };
                                if (value === "promote") delete next[s.student];
                                else next[s.student] = value;
                                return next;
                              });
                            }}
                          >
                            <option value="promote">{promoteLabel}</option>
                            {isPromotion ? <option value="repeat">Repeat class</option> : null}
                            <option value="withdraw">Withdraw (leaves)</option>
                            <option value="graduate">Graduate</option>
                          </Select>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ))}
            {plan.students.length === 0 ? (
              <p className="text-sm text-ink/70">No active students in the source term.</p>
            ) : null}
          </CardBody>
        </Card>
      ) : null}

      {plan ? (
        <Card>
          <CardHeader>
            <CardTitle>{isPromotion ? "4" : "3"}. Also copy into the new term</CardTitle>
          </CardHeader>
          <CardBody className="space-y-2 text-sm">
            {(
              [
                ["copy_subject_assignments", `Subject teachers (${plan.copies.subject_assignments} to copy)`],
                ["copy_form_teachers", `Form teachers (${plan.copies.form_teachers} to copy)`],
                ["copy_assessment_schemes", `Assessment schemes (${plan.copies.assessment_schemes} to copy)`],
                ["copy_timetable", `Timetable (${plan.copies.timetable_lessons ?? 0} lessons to copy)`],
                ["make_target_current", "Make the new term the current term"],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="flex items-start gap-2">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={options[key]}
                  onChange={(e) => setOptions((o) => ({ ...o, [key]: e.target.checked }))}
                />
                <span>{label}</span>
              </label>
            ))}
            <p className="text-xs text-ink/70">
              Teachers and schemes stay with the class, not the students: the JSS1 maths teacher
              stays JSS1 maths. Anything already set in the new term is kept. Fees are not copied.
            </p>
            {plan.copies_skipped.subject_assignments_inactive_teacher ||
            plan.copies_skipped.form_teachers_inactive_teacher ? (
              <p className="text-xs text-ink/70">
                Assignments of deactivated teachers are not copied.
              </p>
            ) : null}
            {plan.copies_skipped.assessment_schemes_incomplete ? (
              <p className="text-xs text-danger-ink">
                {plan.copies_skipped.assessment_schemes_incomplete} scheme(s) don&apos;t total 100% and
                won&apos;t be copied.
              </p>
            ) : null}
          </CardBody>
        </Card>
      ) : null}

      {plan ? (
        <Card className="border-ink">
          <CardBody className="space-y-3">
            <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-5">
              {(
                [
                  ["Enrol", plan.totals.enroll],
                  ["Graduate", plan.totals.graduate],
                  ["Withdraw", plan.totals.withdraw],
                  ["Already enrolled", plan.totals.already_enrolled],
                  ["Need an arm", plan.totals.conflict],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="rounded-[var(--radius-nb-sm)] border border-ink/25 dark:border-ink/40 p-2">
                  <p className="text-xs text-ink/70">{label}</p>
                  <p className="text-lg font-bold" style={{ fontFamily: "var(--font-mono)" }}>{value}</p>
                </div>
              ))}
            </div>
            {plan.conflicts.length ? (
              <ul className="list-disc pl-5 text-sm text-danger-ink">
                {plan.conflicts.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            ) : null}
            <div className="flex flex-wrap items-center gap-3">
              <Button onClick={() => setConfirmOpen(true)} disabled={!canRun}>
                {isPromotion ? "Run promotion" : "Run rollover"}
              </Button>
              {preview.isFetching ? <span className="text-sm text-ink/70">Updating preview…</span> : null}
            </div>
          </CardBody>
        </Card>
      ) : null}

      <Modal
        open={confirmOpen}
        onClose={() => !run.isPending && setConfirmOpen(false)}
        title={isPromotion ? "Run promotion" : "Run rollover"}
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmOpen(false)} disabled={run.isPending}>
              Cancel
            </Button>
            <Button onClick={() => run.mutate()} disabled={run.isPending}>
              {run.isPending ? "Working…" : "Confirm"}
            </Button>
          </>
        }
      >
        {plan ? (
          <div className="space-y-3 text-sm">
            <p>
              Into <span className="font-semibold">{plan.target_term.session} · {plan.target_term.name} term</span>:
            </p>
            <ul className="list-disc space-y-1 pl-5">
              <li>Enrol {plan.totals.enroll} students</li>
              {plan.totals.graduate ? <li>Mark {plan.totals.graduate} as graduated</li> : null}
              {plan.totals.withdraw ? <li>Mark {plan.totals.withdraw} as withdrawn</li> : null}
              {options.make_target_current ? <li>Make it the current term</li> : null}
            </ul>
            <p className="text-ink/70">
              Students already enrolled in the new term are left as they are, so running this again
              is safe. Individual enrollments can still be changed on the Enrollment page.
            </p>
            {run.isError ? (
              <p className="font-medium text-danger-ink">{formatApiError(run.error, "Rollover failed")}</p>
            ) : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

