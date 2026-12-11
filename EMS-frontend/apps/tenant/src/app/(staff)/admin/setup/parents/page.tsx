"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  PageHeader,
  Pager,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  type BadgeVariant,
} from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { SCHOOL_SETUP_KEY } from "@/components/setup/use-school-setup";
import {
  parentInvitesApi,
  type InviteBatch,
  type InviteChannel,
  type InvitePlan,
  type InviteState,
  type InviteSummary,
} from "@/lib/api/communications";
import { formatApiError } from "@/lib/api/errors";
import { track } from "@/lib/analytics";
import { useAppSession } from "@/lib/auth/use-app-session";
import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format-date";
import { useListParams } from "@/lib/list-params";

const NO_FILTERS = {};

const KEY = ["communications", "parent-invites"] as const;
const LINK = "font-semibold text-accent-1 underline-offset-2 hover:underline";
const CHECKBOX = "h-4 w-4 shrink-0 accent-[var(--color-accent-1)]";

/** Summary boxes, in meter order. */
const STATES: { key: InviteState; label: string; swatch: string }[] = [
  { key: "linked", label: "Signed up", swatch: "bg-success" },
  { key: "invited", label: "Invited", swatch: "bg-accent-1" },
  { key: "failed", label: "Failed", swatch: "bg-danger" },
  { key: "not_invited", label: "Not invited", swatch: "bg-paper-field" },
  { key: "no_contact", label: "No contact", swatch: "bg-kraft" },
];

const CHANNEL_LABEL: Record<InviteBatch["channel"], string> = {
  whatsapp: "WhatsApp",
  email: "Email",
  print: "Printed slip",
};

const BATCH_STATUS: Record<InviteBatch["status"], { label: string; variant: BadgeVariant }> = {
  queued: { label: "Queued", variant: "info" },
  sent: { label: "Sent", variant: "success" },
  failed: { label: "Failed", variant: "danger" },
  cancelled: { label: "Cancelled", variant: "default" },
};

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

function joinNames(names: string[]) {
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : (names[0] ?? "");
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------

function SummaryMeter({ summary }: { summary: InviteSummary }) {
  const { totals } = summary;
  const total = totals.students;
  return (
    <section aria-labelledby="invite-summary" className="space-y-4">
      <div>
        <h2 id="invite-summary" className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
          {totals.linked} of {plural(total, "student")} {totals.linked === 1 ? "has" : "have"} a parent signed up
        </h2>
        {summary.term ? <p className="text-sm text-ink/70">Students in a class in {summary.term.name}.</p> : null}
      </div>
      <div
        className="flex h-4 w-full overflow-hidden rounded-[var(--radius-nb-sm)] border border-ink bg-paper-field"
        role="img"
        aria-label={STATES.map((s) => `${s.label} ${totals[s.key]}`).join(", ")}
      >
        {total
          ? STATES.map((s) =>
              totals[s.key] ? (
                <span key={s.key} className={cn("h-full border-r border-ink last:border-r-0", s.swatch)} style={{ width: `${(totals[s.key] / total) * 100}%` }} />
              ) : null,
            )
          : null}
      </div>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {STATES.map((s) => (
          <div key={s.key} className="rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card px-3 py-2">
            <dt className="flex items-center gap-2 text-xs font-semibold text-ink/70">
              <span className={cn("h-2.5 w-2.5 rounded-full border border-ink", s.swatch)} aria-hidden />
              {s.label}
            </dt>
            <dd className="mt-1 text-2xl font-bold tabular-nums">{totals[s.key]}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

// ---------------------------------------------------------------------------
// Classes
// ---------------------------------------------------------------------------

function ClassTable({
  summary,
  selected,
  onChange,
}: {
  summary: InviteSummary;
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  const all = summary.classes.map((c) => c.arm_id);
  const allChecked = selected.length > 0 && selected.length === all.length;
  return (
    <Table stack>
      <THead>
        <TR>
          <TH className="w-10">
            <input
              type="checkbox"
              className={CHECKBOX}
              aria-label="Choose every class"
              checked={allChecked}
              ref={(el) => {
                if (el) el.indeterminate = selected.length > 0 && !allChecked;
              }}
              onChange={() => onChange(allChecked ? [] : all)}
            />
          </TH>
          <TH>Class</TH>
          <TH className="text-right">Students</TH>
          {STATES.map((s) => (
            <TH key={s.key} className="text-right">
              {s.label}
            </TH>
          ))}
        </TR>
      </THead>
      <TBody>
        {summary.classes.map((c) => {
          const checked = selected.includes(c.arm_id);
          const id = `class-${c.arm_id}`;
          return (
            <TR key={c.arm_id} className={cn("max-sm:!flex max-sm:items-start max-sm:gap-3", checked && "bg-wash-info")}>
              <TD>
                <input
                  id={id}
                  type="checkbox"
                  className={CHECKBOX}
                  checked={checked}
                  onChange={() => onChange(checked ? selected.filter((x) => x !== c.arm_id) : [...selected, c.arm_id])}
                />
              </TD>
              <TD>
                <label htmlFor={id} className="font-semibold">
                  {c.class_name}
                </label>
                {/* Phones: one summary line instead of a column per state. */}
                <span className="block text-xs text-ink/70 sm:hidden">
                  {c.linked} of {c.students} signed up
                  {STATES.filter((s) => s.key !== "linked" && c[s.key])
                    .map((s) => ` · ${c[s.key]} ${s.label.toLowerCase()}`)
                    .join("")}
                </span>
              </TD>
              <TD className="text-right tabular-nums max-sm:!hidden">{c.students}</TD>
              {STATES.map((s) => (
                <TD key={s.key} className={cn("text-right tabular-nums max-sm:!hidden", !c[s.key] && "text-ink/40")}>
                  {c[s.key]}
                </TD>
              ))}
            </TR>
          );
        })}
      </TBody>
    </Table>
  );
}

// ---------------------------------------------------------------------------
// Example message (D10 wording)
// ---------------------------------------------------------------------------

function exampleMessage(plan: InvitePlan, schoolName: string, origin: string) {
  const group = plan.groups[0];
  if (!group) return "";
  const children = group.students
    .map((s) => `${s.name}${s.class_name ? ` (${s.class_name})` : ""}: ••••••••`)
    .join("; ");
  return (
    `Hello ${group.parent_name || "Parent"}, ${schoolName} now shares fees, results and school news ` +
    `with parents on Kowe. Your child's linking code: ${children}. Create your parent account here: ` +
    `${origin}/parents/signup?codes=… Each code works for 30 days. Thank you.`
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default function InviteParentsPage() {
  return (
    <Suspense fallback={null}>
      <InviteParentsInner />
    </Suspense>
  );
}

function InviteParentsInner() {
  const queryClient = useQueryClient();
  const { schoolName } = useAppSession();
  const [selected, setSelected] = useState<string[]>([]);
  const [channels, setChannels] = useState<InviteChannel[]>(["whatsapp", "email"]);
  const [resend, setResend] = useState(false);
  const [plan, setPlan] = useState<InvitePlan | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const list = useListParams({ defaults: NO_FILTERS });
  const { page, setPage } = list;

  const summary = useQuery({ queryKey: [...KEY, "summary"], queryFn: parentInvitesApi.summary });
  const sent = useQuery({
    queryKey: [...KEY, "list", page],
    queryFn: () => parentInvitesApi.list(page),
    placeholderData: keepPreviousData,
  });

  const scope = selected.length ? selected : undefined;
  const scopeLabel = selected.length ? plural(selected.length, "class", "classes") : "all classes";
  const body = { class_arm_ids: scope, channels, resend };

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: KEY });
    void queryClient.invalidateQueries({ queryKey: SCHOOL_SETUP_KEY });
  }

  function changeScope(update: () => void) {
    update();
    setPlan(null);
    setNotice(null);
    setError(null);
  }

  const preview = useMutation({
    mutationFn: (opts: { resend: boolean }) => parentInvitesApi.preview({ ...body, resend: opts.resend }),
    onMutate: () => {
      setError(null);
      setNotice(null);
    },
    onSuccess: (data) => {
      // Several channels can be ticked: "email+whatsapp".
      track("parent_invite_preview_opened", { channel: [...channels].sort().join("+") });
      setPlan(data);
    },
    onError: (err) => setError(formatApiError(err, "Something went wrong. Try again.")),
  });

  const send = useMutation({
    mutationFn: () => parentInvitesApi.send(body),
    onSuccess: (data) => {
      setConfirming(false);
      setPlan(null);
      setResend(false);
      setPage(1);
      setNotice(
        `${plural(data.batches.length, "message")} queued for parents of ${plural(data.totals.students, "student")}. ` +
          "They go out within a minute; check the list below.",
      );
      refresh();
    },
    onError: (err) => {
      setConfirming(false);
      setError(formatApiError(err, "Sending failed. Try again."));
    },
  });

  const slips = useMutation({
    mutationFn: (onlyWithoutContact: boolean) =>
      parentInvitesApi.slipsPdf({ classArmIds: scope, onlyWithoutContact }),
    onMutate: () => {
      setError(null);
      setNotice(null);
    },
    onSuccess: (blob) => {
      saveBlob(blob, "parent-code-slips.pdf");
      setNotice("Slips downloaded. Hand one to each student to take home.");
      refresh();
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Printing slips failed."),
  });

  const resendBatch = useMutation({
    mutationFn: parentInvitesApi.resend,
    onSuccess: () => {
      setNotice("Message queued again.");
      refresh();
    },
    onError: (err) => setError(formatApiError(err, "Something went wrong. Try again.")),
  });

  const data = summary.data;
  const origin = typeof window === "undefined" ? "" : window.location.origin;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-8">
      <PageHeader
        title="Invite parents"
        description="Send each parent their child's linking code. When they sign up, their children are linked to their account."
        actions={
          <Link href="/admin/setup" className={cn(LINK, "text-sm")}>
            Back to setup checklist
          </Link>
        }
      />

      {summary.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
      {summary.isError ? <p className="text-sm text-danger">{formatApiError(summary.error, "Could not load the summary.")}</p> : null}

      {data && !data.term ? (
        <EmptyState
          headline="Set the current term first"
          body="Invites go to parents of students in a class this term."
          primaryAction={
            <Link href="/admin/academics" className={LINK}>
              Open academics
            </Link>
          }
        />
      ) : null}

      {data?.term && data.totals.students === 0 ? (
        <EmptyState
          headline="No students in a class yet"
          body="Add or import students and place them in classes, then come back to invite their parents."
          primaryAction={
            <Link href="/admin/students/import" className={LINK}>
              Import students
            </Link>
          }
        />
      ) : null}

      {data?.term && data.totals.students > 0 ? (
        <>
          <SummaryMeter summary={data} />

          {notice ? (
            <p role="status" className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-success px-3 py-2 text-sm font-medium">
              {notice}
            </p>
          ) : null}
          {error ? (
            <p role="alert" className="rounded-[var(--radius-nb-sm)] border border-ink bg-wash-danger px-3 py-2 text-sm font-medium">
              {error}
            </p>
          ) : null}

          <section aria-labelledby="classes-heading" className="space-y-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="classes-heading" className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
                Classes
              </h2>
              <p className="text-sm text-ink/70">
                {selected.length ? `${scopeLabel} chosen. ` : "Choose classes, or leave all unticked to use every class. "}
                {selected.length ? (
                  <button type="button" className={LINK} onClick={() => changeScope(() => setSelected([]))}>
                    Clear
                  </button>
                ) : null}
              </p>
            </div>
            <ClassTable summary={data} selected={selected} onChange={(ids) => changeScope(() => setSelected(ids))} />
          </section>

          <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
            <Card>
              <CardHeader>
                <CardTitle>Send by WhatsApp or email</CardTitle>
              </CardHeader>
              <CardBody className="space-y-4">
                <fieldset className="space-y-2">
                  <legend className="text-sm font-semibold">Channels</legend>
                  <p className="text-sm text-ink/70">
                    One message per parent, listing all their children. WhatsApp is used where the contact has a phone, otherwise email.
                  </p>
                  <div className="flex flex-wrap gap-4">
                    {(["whatsapp", "email"] as const).map((ch) => (
                      <label key={ch} className="flex items-center gap-2 text-sm font-medium">
                        <input
                          type="checkbox"
                          className={CHECKBOX}
                          checked={channels.includes(ch)}
                          disabled={channels.length === 1 && channels.includes(ch)}
                          onChange={() =>
                            changeScope(() =>
                              setChannels(channels.includes(ch) ? channels.filter((c) => c !== ch) : [...channels, ch]),
                            )
                          }
                        />
                        {CHANNEL_LABEL[ch]}
                      </label>
                    ))}
                  </div>
                </fieldset>

                {!plan ? (
                  <Button onClick={() => preview.mutate({ resend })} disabled={preview.isPending}>
                    {preview.isPending ? "Checking…" : `Check who gets a message (${scopeLabel})`}
                  </Button>
                ) : (
                  <PlanResult
                    plan={plan}
                    resend={resend}
                    printing={slips.isPending}
                    onResendChange={(value) => {
                      setResend(value);
                      preview.mutate({ resend: value });
                    }}
                    onPrintMissing={() => slips.mutate(true)}
                    onSend={() => setConfirming(true)}
                    onCancel={() => setPlan(null)}
                  />
                )}
              </CardBody>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Print code slips</CardTitle>
              </CardHeader>
              <CardBody className="space-y-3">
                <p className="text-sm text-ink/70">
                  An A4 sheet of 8 slips with each child&apos;s code and a QR code to sign up. For {scopeLabel}.
                </p>
                <div className="flex flex-col gap-2">
                  <Button variant="secondary" onClick={() => slips.mutate(false)} disabled={slips.isPending}>
                    {slips.isPending ? "Preparing PDF…" : "Every student without a parent account"}
                  </Button>
                  <Button variant="secondary" onClick={() => slips.mutate(true)} disabled={slips.isPending}>
                    Only students no message can reach
                  </Button>
                </div>
              </CardBody>
            </Card>
          </div>

          <SentTable
            data={sent.data}
            loading={sent.isLoading}
            busy={sent.isFetching}
            page={page}
            onPage={setPage}
            resending={resendBatch.isPending ? resendBatch.variables : undefined}
            onResend={(batch) => resendBatch.mutate(batch)}
          />
        </>
      ) : null}

      <Modal
        open={confirming && Boolean(plan)}
        onClose={() => setConfirming(false)}
        title={plan ? `Send ${plural(plan.totals.messages, "message")}?` : "Send"}
        className="w-[min(100%-2rem,34rem)]"
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
            <Button onClick={() => send.mutate()} disabled={send.isPending}>
              {send.isPending ? "Sending…" : plan ? `Send ${plural(plan.totals.messages, "message")}` : "Send"}
            </Button>
          </>
        }
      >
        {plan ? (
          <div className="space-y-3 text-sm">
            <p>
              {[
                plan.totals.whatsapp ? `${plan.totals.whatsapp} by WhatsApp` : null,
                plan.totals.email ? `${plan.totals.email} by email` : null,
              ]
                .filter(Boolean)
                .join(" and ")}
              , to parents of {plural(plan.totals.students, "student")}. Here is what the first parent gets:
            </p>
            <blockquote className="rounded-[var(--radius-nb-sm)] border border-ink bg-paper px-3 py-2 leading-relaxed">
              {exampleMessage(plan, schoolName, origin)}
            </blockquote>
            <p className="text-ink/70">Each child&apos;s code is filled in when the message is sent.</p>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Preview result
// ---------------------------------------------------------------------------

function PlanResult({
  plan,
  resend,
  printing,
  onResendChange,
  onPrintMissing,
  onSend,
  onCancel,
}: {
  plan: InvitePlan;
  resend: boolean;
  printing: boolean;
  onResendChange: (value: boolean) => void;
  onPrintMissing: () => void;
  onSend: () => void;
  onCancel: () => void;
}) {
  const t = plan.totals;
  const unreachable = t.no_contact + t.invalid;
  return (
    <div className="space-y-4">
      <div className="rounded-[var(--radius-nb-sm)] border border-ink bg-paper px-3 py-2 text-sm">
        {t.messages ? (
          <p>
            <span className="font-semibold">{plural(t.messages, "message")}</span> to parents of{" "}
            {plural(t.students, "student")}
            {t.whatsapp && t.email ? ` (${t.whatsapp} WhatsApp, ${t.email} email)` : ""}.
          </p>
        ) : (
          <p className="font-semibold">No one to message here.</p>
        )}
        {t.already_linked ? (
          <p className="text-ink/70">{plural(t.already_linked, "student")} already {t.already_linked === 1 ? "has" : "have"} a parent signed up.</p>
        ) : null}
      </div>

      {t.recently_invited || resend ? (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className={cn(CHECKBOX, "mt-0.5")}
            checked={resend}
            onChange={(e) => onResendChange(e.target.checked)}
          />
          <span>
            {resend
              ? "Including parents messaged in the last 24 hours."
              : `${plural(t.recently_invited, "student")}' parents were messaged in the last 24 hours and are left out. Tick to message them again.`}
          </span>
        </label>
      ) : null}

      {plan.invalid.length ? (
        <div className="space-y-1 text-sm">
          <p className="font-semibold">{plural(plan.invalid.length, "contact")} can&apos;t be used</p>
          <ul className="space-y-1">
            {plan.invalid.map((s) => (
              <li key={s.id}>
                <Link href={`/admin/students/${s.id}`} className={LINK}>
                  {s.name}
                </Link>
                <span className="text-ink/70">
                  {s.class_name ? ` (${s.class_name})` : ""}: {s.reason}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {unreachable ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-3 py-2 text-sm">
          <p>
            {plural(unreachable, "student")} {unreachable === 1 ? "needs" : "need"} a printed slip
            {t.no_contact ? ` (${t.no_contact} with no contact)` : ""}.
          </p>
          <Button size="sm" variant="secondary" onClick={onPrintMissing} disabled={printing}>
            {printing ? "Preparing PDF…" : "Print slips for these"}
          </Button>
        </div>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button onClick={onSend} disabled={!t.messages}>
          Send {plural(t.messages, "message")}
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          Change choices
        </Button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Sent list
// ---------------------------------------------------------------------------

function SentTable({
  data,
  loading,
  busy,
  page,
  onPage,
  resending,
  onResend,
}: {
  data?: { count: number; page_size: number; results: InviteBatch[] };
  loading: boolean;
  busy: boolean;
  page: number;
  onPage: (page: number) => void;
  resending?: string;
  onResend: (batch: string) => void;
}) {
  return (
    <section aria-labelledby="sent-heading" className="space-y-3">
      <h2 id="sent-heading" className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
        Sent
      </h2>
      {loading ? <p className="text-sm text-ink/70">Loading…</p> : null}
      {data && data.results.length === 0 ? (
        <p className="text-sm text-ink/70">Nothing sent or printed yet.</p>
      ) : null}
      {data && data.results.length ? (
        <Table stack>
          <THead>
            <TR>
              <TH>When</TH>
              <TH>How</TH>
              <TH>To</TH>
              <TH>Students</TH>
              <TH>Status</TH>
              <TH>
                <span className="sr-only">Actions</span>
              </TH>
            </TR>
          </THead>
          <TBody>
            {data.results.map((b) => {
              const s = BATCH_STATUS[b.status];
              return (
                <TR key={b.batch}>
                  <TD className="whitespace-nowrap">{formatDateTime(b.created_at)}</TD>
                  <TD>{CHANNEL_LABEL[b.channel]}</TD>
                  <TD>
                    {b.channel === "print" ? (
                      <span className="text-ink/70">Handed out</span>
                    ) : (
                      <>
                        <span className="font-medium">{b.parent_name || "Parent"}</span>
                        <span className="block text-xs text-ink/70" style={{ fontFamily: "var(--font-mono)" }}>
                          {b.to}
                        </span>
                      </>
                    )}
                  </TD>
                  <TD>
                    {b.channel === "print" && b.students.length > 3
                      ? plural(b.students.length, "student")
                      : joinNames(b.students.map((st) => st.name))}
                  </TD>
                  <TD>
                    <Badge variant={s.variant}>{s.label}</Badge>
                    {b.status === "failed" && b.error_message ? (
                      <span className="mt-1 block text-xs text-ink/70">{b.error_message}</span>
                    ) : null}
                  </TD>
                  <TD className="text-right">
                    {b.status === "failed" ? (
                      <Button size="sm" variant="secondary" onClick={() => onResend(b.batch)} disabled={resending === b.batch}>
                        {resending === b.batch ? "Queuing…" : "Resend"}
                      </Button>
                    ) : null}
                  </TD>
                </TR>
              );
            })}
          </TBody>
        </Table>
      ) : null}
      {data && data.count > 0 ? (
        <Pager
          label="Sent invites"
          page={page}
          pageSize={data.page_size}
          count={data.count}
          onPage={onPage}
          busy={busy}
          noun={["batch", "batches"]}
        />
      ) : null}
    </section>
  );
}
