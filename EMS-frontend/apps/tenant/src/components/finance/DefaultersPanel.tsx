"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { ExportButton } from "@/components/exports/ExportButton";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  Input,
  KpiCard,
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
} from "@/components/ui";
import { Modal, Toast, SearchPicker } from "@/components/ui/client";
import { academicsApi, currentTerm } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import {
  defaultersApi,
  type DefaulterFilters,
  type DefaulterRow,
  type ReminderChannel,
  type ReminderPlan,
} from "@/lib/api/finance";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatDay } from "@/lib/format-date";
import { formatNaira } from "@/lib/format-money";
import { useFinanceBase } from "@/lib/finance/use-finance-base";

const CHANNEL_LABEL: Record<ReminderChannel, string> = {
  email: "Email",
  whatsapp: "WhatsApp",
  both: "Email and WhatsApp",
};

function count(n: number, one: string, many: string) {
  return `${n} ${n === 1 ? one : many}`;
}

/** Plain-language lines for what a send will leave out. */
function skippedLines(plan: ReminderPlan): string[] {
  const s = plan.skipped;
  const lines: string[] = [];
  if (s.cooldown)
    lines.push(
      `${count(s.cooldown, "message", "messages")} not sent again: already reminded in the last ${plan.cooldown_days} days`,
    );
  if (s.no_guardian)
    lines.push(
      `${count(s.no_guardian, "student has", "students have")} no guardian on record`,
    );
  if (s.no_account)
    lines.push(
      `${count(s.no_account, "guardian hasn't", "guardians haven't")} created a parent account, so can't be messaged`,
    );
  if (s.no_phone)
    lines.push(
      `${count(s.no_phone, "guardian has", "guardians have")} no phone number for WhatsApp`,
    );
  if (s.opted_out)
    lines.push(
      `${count(s.opted_out, "message is", "messages are")} not sent because the parent turned that channel off`,
    );
  if (s.paid)
    lines.push(
      `${count(s.paid, "invoice was", "invoices were")} paid off since the list loaded`,
    );
  return lines;
}

function GuardianCell({ row }: { row: DefaulterRow }) {
  if (row.guardians.length === 0) {
    return <Badge variant="danger">No guardian</Badge>;
  }
  return (
    <ul className="space-y-1">
      {row.guardians.map((g) => (
        <li key={g.guardian_id} className="text-sm">
          <span className="font-medium">{g.name}</span>
          {g.phone ? (
            <a
              href={`tel:${g.phone}`}
              className="-my-2.5 ml-2 inline-flex min-h-11 items-center font-mono text-ink/70 underline decoration-dotted sm:my-0 sm:min-h-0"
            >
              {g.phone}
            </a>
          ) : null}
          {!g.can_email ? (
            <span className="ml-2 text-xs text-ink/70">no parent account</span>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

export function DefaultersPanel() {
  const queryClient = useQueryClient();
  const financeBase = useFinanceBase();
  const { role } = useAuth();
  const terms = useQuery({
    queryKey: ["academics", "terms"],
    queryFn: academicsApi.terms.list,
  });
  const classLevels = useQuery({
    queryKey: ["academics", "class-levels"],
    queryFn: academicsApi.classLevels.list,
  });
  const arms = useQuery({
    queryKey: ["academics", "arms"],
    queryFn: academicsApi.arms.list,
  });

  const [filters, setFilters] = useState<DefaulterFilters>({});
  const [minBalanceDraft, setMinBalanceDraft] = useState("");
  const [searchDraft, setSearchDraft] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [sendOpen, setSendOpen] = useState(false);
  const [channel, setChannel] = useState<ReminderChannel>("email");
  const [toast, setToast] = useState<string | null>(null);

  // Default to the school's current term once terms load.
  useEffect(() => {
    if (!filters.term && terms.data) {
      const current = currentTerm(terms.data);
      if (current) setFilters((f) => ({ ...f, term: current.id }));
    }
  }, [terms.data, filters.term]);

  // Apply typed filters after a pause, not on every keystroke.
  useEffect(() => {
    const t = setTimeout(() => {
      setFilters((f) => ({
        ...f,
        min_balance: minBalanceDraft.replace(/[,\s₦]/g, "") || undefined,
        search: searchDraft.trim() || undefined,
      }));
    }, 350);
    return () => clearTimeout(t);
  }, [minBalanceDraft, searchDraft]);

  const list = useQuery({
    queryKey: ["finance", "defaulters", filters],
    queryFn: () => defaultersApi.list(filters),
    enabled: Boolean(filters.term) || terms.isSuccess,
  });
  const rows = useMemo(() => list.data?.results ?? [], [list.data]);

  // Drop selections that left the list after a filter change.
  useEffect(() => {
    setSelected((prev) => {
      const visible = new Set(rows.map((r) => r.invoice_id));
      const next = new Set([...prev].filter((id) => visible.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [rows]);

  const reachableIds = rows.filter((r) => r.reachable).map((r) => r.invoice_id);
  const allSelected =
    reachableIds.length > 0 && reachableIds.every((id) => selected.has(id));
  const termId = list.data?.term.id ?? filters.term ?? "";
  const selectedIds = [...selected];

  const preview = useQuery({
    queryKey: [
      "finance",
      "defaulters",
      "preview",
      termId,
      channel,
      selectedIds.sort().join(","),
    ],
    queryFn: () =>
      defaultersApi.remind({
        term: termId,
        invoice_ids: selectedIds,
        channel,
        dry_run: true,
      }),
    enabled: sendOpen && selectedIds.length > 0 && Boolean(termId),
  });

  const send = useMutation({
    mutationFn: () =>
      defaultersApi.remind({
        term: termId,
        invoice_ids: selectedIds,
        channel,
        dry_run: false,
      }),
    onSuccess: (result) => {
      setSendOpen(false);
      setSelected(new Set());
      setToast(
        `Queued ${result.messages} reminder${result.messages === 1 ? "" : "s"} to ${result.guardians} guardian${result.guardians === 1 ? "" : "s"}.`,
      );
      void queryClient.invalidateQueries({
        queryKey: ["finance", "defaulters"],
      });
    },
  });

  const armsForClass = (arms.data ?? []).filter(
    (a) => !filters.class_level || a.class_level === filters.class_level,
  );

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const plan = preview.data;
  const totals = list.data?.totals;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Fees owed"
        description="Students with a balance this term, and reminders to their parents"
        actions={
          <div className="flex flex-wrap items-start gap-2">
            <ExportButton
              kind="feesOwed"
              name={`fees-owed-${list.data?.term.label ?? ""}`}
              params={{ ...filters, term: termId }}
              disabled={!list.data || list.data.results.length === 0}
            />
            <Button
              size="sm"
              disabled={selected.size === 0}
              onClick={() => {
                send.reset();
                setSendOpen(true);
              }}
            >
              {selected.size
                ? `Remind ${selected.size} selected`
                : "Send reminder"}
            </Button>
          </div>
        }
      />

      <Card>
        <CardBody className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="sm:col-span-2 lg:col-span-2">
            <Label htmlFor="owed-term">Term</Label>
            <Select
              id="owed-term"
              value={filters.term ?? ""}
              onChange={(e) =>
                setFilters((f) => ({ ...f, term: e.target.value || undefined }))
              }
            >
              {(terms.data ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.session_name ? `${t.session_name} · ` : ""}
                  {t.name} term{t.is_active ? " (current)" : ""}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="owed-class">Class</Label>
            <SearchPicker
              id="owed-class"
              value={filters.class_level ?? ""}
              onChange={(next) =>
                setFilters((f) => ({
                  ...f,
                  class_level: next || undefined,
                  arm: undefined,
                }))
              }
              allLabel="All classes"
              options={(classLevels.data ?? []).map((c) => ({ id: c.id, label: c.name }))}
              placeholder="Type a class, e.g. JSS1"
            />
          </div>
          <div>
            <Label htmlFor="owed-arm">Arm</Label>
            <Select
              id="owed-arm"
              value={filters.arm ?? ""}
              disabled={!filters.class_level}
              onChange={(e) =>
                setFilters((f) => ({ ...f, arm: e.target.value || undefined }))
              }
            >
              <option value="">All arms</option>
              {armsForClass.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="owed-min">Owes at least (₦)</Label>
            <Input
              id="owed-min"
              inputMode="decimal"
              placeholder="e.g. 10000"
              value={minBalanceDraft}
              onChange={(e) => setMinBalanceDraft(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="owed-search">Student</Label>
            <Input
              id="owed-search"
              placeholder="Name or admission no."
              value={searchDraft}
              onChange={(e) => setSearchDraft(e.target.value)}
            />
          </div>
        </CardBody>
      </Card>

      {list.isError ? (
        <p role="alert" className="text-sm text-danger-ink">
          {formatApiError(list.error, "Could not load fees owed")}
        </p>
      ) : null}

      {totals ? (
        <div className="grid gap-4 sm:grid-cols-3">
          <KpiCard label="Students owing" value={String(totals.students)} />
          <KpiCard
            label="Total owed"
            value={formatNaira(Number(totals.balance))}
            tone="coral"
          />
          <KpiCard
            label="Can't be reminded"
            value={String(totals.unreachable)}
            delta={
              totals.unreachable
                ? "No guardian or parent account"
                : "Every parent can be reached"
            }
          />
        </div>
      ) : null}

      {list.data && list.data.by_class.length > 1 ? (
        <Card>
          <CardHeader>
            <CardTitle as="h2">By class</CardTitle>
          </CardHeader>
          <CardBody className="p-0 sm:p-0">
            <Table bare>
              <THead>
                <TR>
                  <TH>Class</TH>
                  <TH className="text-right">Students</TH>
                  <TH className="text-right">Owed</TH>
                </TR>
              </THead>
              <TBody>
                {list.data.by_class.map((c) => (
                  <TR key={c.class_level_name}>
                    <TD>{c.class_level_name}</TD>
                    <TD className="text-right">{c.students}</TD>
                    <TD className="text-right">
                      <Money amount={Number(c.balance)} />
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </CardBody>
        </Card>
      ) : null}

      <Card>
        <CardBody className="p-0 sm:p-0">
          {list.isLoading || (!list.data && !list.isError) ? (
            <p className="p-4 text-sm text-ink/70">Loading…</p>
          ) : rows.length === 0 ? (
            <div className="p-4">
              <EmptyState
                headline="Nobody owes anything here"
                body="No invoice in this term has a balance with these filters."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <Table bare>
                <THead>
                  <TR>
                    <TH className="w-12">
                      <label className="-m-2 flex size-11 cursor-pointer items-center justify-center has-[:disabled]:cursor-not-allowed">
                        <input
                          type="checkbox"
                          aria-label="Select everyone on this page who can be reminded"
                          className="size-5 accent-accent-1 dark:accent-accent-1-ink"
                          checked={allSelected}
                          disabled={reachableIds.length === 0}
                          onChange={() =>
                            setSelected(
                              allSelected ? new Set() : new Set(reachableIds),
                            )
                          }
                        />
                      </label>
                    </TH>
                    <TH>Student</TH>
                    <TH>Class</TH>
                    <TH className="text-right">Balance</TH>
                    <TH>Last payment</TH>
                    <TH>Guardians</TH>
                    <TH>Last reminder</TH>
                  </TR>
                </THead>
                <TBody>
                  {rows.map((row) => (
                    <TR key={row.invoice_id}>
                      <TD>
                        <label
                          className="-m-2 flex size-11 cursor-pointer items-center justify-center has-[:disabled]:cursor-not-allowed"
                          title={row.reachable ? undefined : "No parent account to message"}
                        >
                          <input
                            type="checkbox"
                            aria-label={
                              row.reachable
                                ? `Select ${row.student_name}`
                                : `${row.student_name}: can't be reminded, no parent account to message`
                            }
                            className="size-5 accent-accent-1 dark:accent-accent-1-ink"
                            checked={selected.has(row.invoice_id)}
                            disabled={!row.reachable}
                            onChange={() => toggle(row.invoice_id)}
                          />
                        </label>
                      </TD>
                      <TD>
                        <Link
                          href={`${financeBase}/invoices/${row.invoice_id}`}
                          className="font-medium underline decoration-ink/30 hover:decoration-ink"
                        >
                          {row.student_name}
                        </Link>
                        <div className="font-mono text-xs text-ink/70">
                          {row.admission_number}
                        </div>
                      </TD>
                      <TD className="whitespace-nowrap">{row.class_name}</TD>
                      <TD className="whitespace-nowrap text-right">
                        <Money
                          amount={Number(row.balance)}
                          className="font-semibold"
                        />
                        <div className="text-xs text-ink/70">
                          of {formatNaira(Number(row.invoice_total))}
                          {row.fee_names ? ` · ${row.fee_names}` : ""}
                        </div>
                      </TD>
                      <TD className="whitespace-nowrap text-sm">
                        {row.last_payment_at ? (
                          formatDay(row.last_payment_at)
                        ) : (
                          <span className="text-ink/70">None yet</span>
                        )}
                      </TD>
                      <TD>
                        <GuardianCell row={row} />
                      </TD>
                      <TD className="whitespace-nowrap text-sm">
                        {row.last_reminded_at ? (
                          <>
                            {formatDay(row.last_reminded_at)}
                            {row.reminder_available_at &&
                            new Date(row.reminder_available_at) > new Date() ? (
                              <div className="text-xs text-ink/70">
                                again from{" "}
                                {formatDay(row.reminder_available_at)}
                              </div>
                            ) : null}
                          </>
                        ) : (
                          <span className="text-ink/70">Never</span>
                        )}
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
          )}
        </CardBody>
      </Card>

      <Modal
        open={sendOpen}
        onClose={() => !send.isPending && setSendOpen(false)}
        title="Send fee reminder"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setSendOpen(false)}
              disabled={send.isPending}
            >
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={send.isPending || !plan || plan.messages === 0}
              onClick={() => send.mutate()}
            >
              {send.isPending
                ? "Sending…"
                : plan && plan.messages > 0
                  ? `Send ${plan.messages} reminder${plan.messages === 1 ? "" : "s"}`
                  : "Send"}
            </Button>
          </>
        }
      >
        <div className="space-y-4 text-sm">
          <div className="max-w-xs">
            <Label htmlFor="remind-channel">Send by</Label>
            <Select
              id="remind-channel"
              value={channel}
              onChange={(e) => setChannel(e.target.value as ReminderChannel)}
            >
              {(Object.keys(CHANNEL_LABEL) as ReminderChannel[]).map((c) => (
                <option key={c} value={c}>
                  {CHANNEL_LABEL[c]}
                </option>
              ))}
            </Select>
          </div>

          {preview.isLoading ? (
            <p className="text-ink/70">Checking who can be reached…</p>
          ) : null}
          {preview.isError ? (
            <p role="alert" className="text-danger-ink">
              {formatApiError(preview.error, "Could not check recipients")}
            </p>
          ) : null}
          {plan ? (
            <>
              {plan.messages > 0 ? (
                <p>
                  <span className="font-semibold">
                    {plan.messages} message{plan.messages === 1 ? "" : "s"}
                  </span>{" "}
                  to {plan.guardians} guardian{plan.guardians === 1 ? "" : "s"}{" "}
                  about {plan.students} student{plan.students === 1 ? "" : "s"}.
                </p>
              ) : (
                <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-3 py-2 font-medium">
                  Nobody will receive this reminder.
                  {plan.skipped.cooldown
                    ? ` Everyone selected was reminded in the last ${plan.cooldown_days} days.`
                    : " None of the selected guardians can be reached on this channel."}
                </p>
              )}
              {skippedLines(plan).length ? (
                <div>
                  <p className="font-medium">Left out:</p>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-ink/80">
                    {skippedLines(plan).map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          ) : null}

          <div className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-dashed border-ink/40 bg-paper px-3 py-2 text-ink/80">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink/70">
              What parents get
            </p>
            <p className="mt-1">
              A reminder that their child has an outstanding balance for the
              term, the amount still owed when the message goes out, and a link
              to pay in the parent app. Anyone who pays in the meantime
              isn&apos;t sent one.
            </p>
          </div>
          {send.isError ? (
            <p role="alert" className="text-danger-ink">
              {formatApiError(send.error, "Could not send reminders")}
            </p>
          ) : null}
        </div>
      </Modal>

      <Toast
        open={toast !== null}
        message={
          toast
            ? `${toast}${role === "admin" ? " Track delivery on the Notifications page." : ""}`
            : ""
        }
        onClose={() => setToast(null)}
      />
    </div>
  );
}
