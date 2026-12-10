"use client";

import { Suspense, useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Pager,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Textarea,
} from "@/components/ui";
import { Modal, Toast } from "@/components/ui/client";
import { academicsApi, currentTerm } from "@/lib/api/academics";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";

const NO_FILTERS = {};
import {
  announcementsApi,
  type Announcement,
  type AnnouncementAudience,
  type AnnouncementChannels,
  type AnnouncementDraft,
  type AnnouncementPlan,
  type ChannelDelivery,
} from "@/lib/api/communications";
import { formatApiError } from "@/lib/api/errors";
import { formatDateTime } from "@/lib/format-date";

const MAX_BODY = 2000;

const CHANNEL_LABEL: Record<AnnouncementChannels, string> = {
  portal: "Parent app only",
  email: "Parent app and email",
  whatsapp: "Parent app and WhatsApp",
  both: "Parent app, email and WhatsApp",
};

function plural(n: number, word: string, many = `${word}s`) {
  return `${n} ${n === 1 ? word : many}`;
}

function leftOutLines(plan: AnnouncementPlan, channels: AnnouncementChannels) {
  const lines: string[] = [];
  const s = plan.skipped;
  if (s.no_guardian)
    lines.push(`${plural(s.no_guardian, "student")} with no parent or guardian on record`);
  if (s.no_account)
    lines.push(
      `${plural(s.no_account, "guardian")} without a Kowe account (they need to sign up and link their child)`,
    );
  if (s.no_phone && (channels === "whatsapp" || channels === "both"))
    lines.push(`${plural(s.no_phone, "guardian")} with no phone number for WhatsApp`);
  return lines;
}

function deliveryText(delivery: Announcement["delivery"], channels: AnnouncementChannels) {
  if (channels === "portal") return "In the parent app only";
  const parts: string[] = [];
  for (const [channel, label] of [
    ["email", "Email"],
    ["whatsapp", "WhatsApp"],
  ] as const) {
    const d: ChannelDelivery | undefined = delivery[channel];
    if (!d) continue;
    const bits = [`${d.sent} sent`];
    if (d.queued) bits.push(`${d.queued} waiting`);
    if (d.failed) bits.push(`${d.failed} failed`);
    parts.push(`${label}: ${bits.join(", ")}`);
  }
  return parts.join(" · ") || "No messages sent";
}

function hasFailures(a: Announcement) {
  return Object.values(a.delivery).some((d) => (d?.failed ?? 0) > 0);
}

export default function AnnouncementsPage() {
  return (
    <Suspense fallback={null}>
      <AnnouncementsInner />
    </Suspense>
  );
}

function AnnouncementsInner() {
  const queryClient = useQueryClient();
  const list = useListParams({ defaults: NO_FILTERS });
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [audience, setAudience] = useState<AnnouncementAudience>("school");
  const [classLevel, setClassLevel] = useState("");
  const [arm, setArm] = useState("");
  const [channels, setChannels] = useState<AnnouncementChannels>("email");
  const [reviewOpen, setReviewOpen] = useState(false);
  const [viewing, setViewing] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: academicsApi.terms.list });
  const classLevels = useQuery({
    queryKey: ["academics", "class-levels"],
    queryFn: academicsApi.classLevels.list,
  });
  const arms = useQuery({ queryKey: ["academics", "arms"], queryFn: academicsApi.arms.list });
  const sent = useQuery({
    queryKey: ["announcements", "list", list.page],
    queryFn: () => announcementsApi.page(list.page),
    placeholderData: keepPreviousData,
    // Keep delivery counts live while messages are still being sent.
    refetchInterval: (query) =>
      (query.state.data?.results ?? []).some((a) =>
        Object.values(a.delivery).some((d) => (d?.queued ?? 0) > 0),
      )
        ? 5000
        : false,
  });
  useClampPage(list, sent);
  const sentRows = sent.data?.results ?? [];
  const detail = useQuery({
    queryKey: ["announcements", viewing],
    queryFn: () => announcementsApi.detail(viewing!),
    enabled: Boolean(viewing),
  });

  const term = currentTerm(terms.data);
  const armOptions = useMemo(() => {
    const levels = new Map((classLevels.data ?? []).map((l) => [l.id, l.name]));
    return (arms.data ?? [])
      .map((a) => ({ id: a.id, label: `${levels.get(a.class_level) ?? ""} ${a.name}`.trim() }))
      .sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }));
  }, [arms.data, classLevels.data]);

  const draft: AnnouncementDraft = {
    title: title.trim(),
    body: body.trim(),
    audience,
    channels,
    ...(audience === "class_level" ? { class_level: classLevel } : {}),
    ...(audience === "arm" ? { arm } : {}),
  };
  const audienceChosen =
    audience === "school" || (audience === "class_level" ? classLevel : arm) !== "";
  const canReview = Boolean(draft.title && draft.body && audienceChosen && term);
  const audienceLabel =
    audience === "school"
      ? "the whole school"
      : audience === "class_level"
        ? (classLevels.data?.find((l) => l.id === classLevel)?.name ?? "")
        : (armOptions.find((a) => a.id === arm)?.label ?? "");

  const preview = useQuery({
    queryKey: ["announcements", "preview", JSON.stringify(draft)],
    queryFn: () => announcementsApi.preview(draft),
    enabled: reviewOpen && canReview,
  });
  const plan = preview.data;

  const send = useMutation({
    mutationFn: () => announcementsApi.send(draft),
    onSuccess: (result) => {
      setReviewOpen(false);
      setTitle("");
      setBody("");
      const n = result.guardians;
      setToast(
        channels === "portal"
          ? `Posted to the parent app for ${plural(n, "guardian")}.`
          : `Sending to ${plural(n, "guardian")}. Delivery updates below.`,
      );
      // Back to page 1 so the new announcement is in view.
      list.setPage(1);
      void queryClient.invalidateQueries({ queryKey: ["announcements"] });
    },
  });

  const viewed = detail.data;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Announcements"
        description="Send a notice to parents: resumption dates, PTA meetings, events. Parents always see it in the parent app; you choose whether it also goes by email or WhatsApp."
      />

      <Card>
        <CardHeader>
          <CardTitle>New announcement</CardTitle>
        </CardHeader>
        <CardBody className="space-y-4">
          {!term && !terms.isLoading ? (
            <p className="text-sm text-danger">
              Set the current term in Academics first. Announcements go to the
              classes students are in this term.
            </p>
          ) : null}
          <div>
            <Label htmlFor="ann-title">Title</Label>
            <Input
              id="ann-title"
              value={title}
              maxLength={120}
              placeholder="e.g. Resumption date"
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="ann-body">Message</Label>
            <Textarea
              id="ann-body"
              rows={6}
              value={body}
              maxLength={MAX_BODY}
              placeholder="School resumes on Monday 12 January at 7:30am. Pupils should come in full uniform."
              onChange={(e) => setBody(e.target.value)}
            />
            <p className="mt-1 text-right text-xs text-ink/60">
              {body.length} / {MAX_BODY}
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <Label htmlFor="ann-audience">Send to</Label>
              <Select
                id="ann-audience"
                value={audience}
                onChange={(e) => setAudience(e.target.value as AnnouncementAudience)}
              >
                <option value="school">Whole school</option>
                <option value="class_level">One class (all arms)</option>
                <option value="arm">One arm</option>
              </Select>
            </div>
            {audience === "class_level" ? (
              <div>
                <Label htmlFor="ann-class">Class</Label>
                <Select
                  id="ann-class"
                  value={classLevel}
                  onChange={(e) => setClassLevel(e.target.value)}
                >
                  <option value="">Choose a class</option>
                  {(classLevels.data ?? []).map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name}
                    </option>
                  ))}
                </Select>
              </div>
            ) : null}
            {audience === "arm" ? (
              <div>
                <Label htmlFor="ann-arm">Arm</Label>
                <Select id="ann-arm" value={arm} onChange={(e) => setArm(e.target.value)}>
                  <option value="">Choose an arm</option>
                  {armOptions.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.label}
                    </option>
                  ))}
                </Select>
              </div>
            ) : null}
            <div>
              <Label htmlFor="ann-channels">Deliver by</Label>
              <Select
                id="ann-channels"
                value={channels}
                onChange={(e) => setChannels(e.target.value as AnnouncementChannels)}
              >
                {(Object.keys(CHANNEL_LABEL) as AnnouncementChannels[]).map((c) => (
                  <option key={c} value={c}>
                    {CHANNEL_LABEL[c]}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div className="flex justify-end">
            <Button
              disabled={!canReview}
              onClick={() => {
                send.reset();
                setReviewOpen(true);
              }}
            >
              Review and send
            </Button>
          </div>
        </CardBody>
      </Card>

      <section className="space-y-3">
        <h2
          className="text-lg font-bold tracking-tight"
          style={{ fontFamily: "var(--font-heading)" }}
        >
          Sent
        </h2>
        {sent.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
        {sent.error ? (
          <p className="text-sm text-danger">
            {formatApiError(sent.error, "Could not load announcements")}
          </p>
        ) : null}
        {sent.data && sent.data.count === 0 ? (
          <EmptyState
            headline="Nothing sent yet"
            body="Announcements you send appear here with how many parents they reached."
          />
        ) : null}
        {sent.data && sent.data.count > 0 ? (
          <Card>
            <div className="overflow-x-auto">
              <Table>
                <THead>
                  <TR>
                    <TH>Sent</TH>
                    <TH>Title</TH>
                    <TH>To</TH>
                    <TH>Guardians</TH>
                    <TH>Delivery</TH>
                    <TH>
                      <span className="sr-only">Actions</span>
                    </TH>
                  </TR>
                </THead>
                <TBody>
                  {sentRows.map((a) => (
                    <TR key={a.id}>
                      <TD className="whitespace-nowrap">{formatDateTime(a.sent_at)}</TD>
                      <TD className="font-semibold">{a.title}</TD>
                      <TD className="whitespace-nowrap">{a.audience_label}</TD>
                      <TD>{a.recipient_count}</TD>
                      <TD className="text-sm">
                        <span className="inline-flex flex-wrap items-center gap-2">
                          {deliveryText(a.delivery, a.channels)}
                          {hasFailures(a) ? <Badge variant="danger">Failures</Badge> : null}
                        </span>
                      </TD>
                      <TD>
                        <Button variant="ghost" size="sm" onClick={() => setViewing(a.id)}>
                          View
                        </Button>
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
            <div className="border-t border-ink/15 px-4 py-3">
              <Pager
                label="Sent announcements"
                page={list.page}
                pageSize={LIST_PAGE_SIZE}
                count={sent.data.count}
                onPage={list.setPage}
                busy={sent.isFetching}
                noun={["announcement", "announcements"]}
              />
            </div>
          </Card>
        ) : null}
      </section>

      <Modal
        open={reviewOpen}
        onClose={() => !send.isPending && setReviewOpen(false)}
        title="Send announcement"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setReviewOpen(false)}
              disabled={send.isPending}
            >
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={send.isPending || !plan || plan.students === 0}
              onClick={() => send.mutate()}
            >
              {send.isPending
                ? "Sending…"
                : plan
                  ? `Send to ${plural(plan.guardians, "guardian")}`
                  : "Send"}
            </Button>
          </>
        }
      >
        <div className="space-y-4 text-sm">
          {preview.isLoading ? <p className="text-ink/70">Checking who will get it…</p> : null}
          {preview.isError ? (
            <p className="text-danger">
              {formatApiError(preview.error, "Could not check recipients")}
            </p>
          ) : null}
          {plan ? (
            <>
              {plan.students === 0 ? (
                <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-3 py-2 font-medium">
                  No students are placed in {audienceLabel} this term, so there
                  is nobody to send to.
                </p>
              ) : (
                <p>
                  Goes to{" "}
                  <span className="font-semibold">{plural(plan.guardians, "guardian")}</span> of{" "}
                  {plural(plan.students, "student")} in {audienceLabel}
                  {channels === "portal"
                    ? ", in the parent app only."
                    : `: ${[
                        plan.by_channel.email !== undefined
                          ? plural(plan.by_channel.email, "email")
                          : null,
                        plan.by_channel.whatsapp !== undefined
                          ? plural(plan.by_channel.whatsapp, "WhatsApp message")
                          : null,
                      ]
                        .filter(Boolean)
                        .join(" and ")}, and in the parent app.`}
                </p>
              )}
              {leftOutLines(plan, channels).length ? (
                <div>
                  <p className="font-medium">Won&apos;t receive it:</p>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-ink/80">
                    {leftOutLines(plan, channels).map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          ) : null}
          <div className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-dashed border-ink/40 bg-paper px-3 py-2">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink/60">
              What parents see
            </p>
            <p className="mt-1 font-semibold">{draft.title}</p>
            <p className="mt-1 whitespace-pre-line text-ink/85">{draft.body}</p>
          </div>
          {send.isError ? (
            <p className="text-danger">{formatApiError(send.error, "Could not send")}</p>
          ) : null}
        </div>
      </Modal>

      <Modal
        open={viewing !== null}
        onClose={() => setViewing(null)}
        title={viewed?.title ?? "Announcement"}
        footer={
          <Button variant="secondary" size="sm" onClick={() => setViewing(null)}>
            Close
          </Button>
        }
      >
        {detail.isLoading ? <p className="text-sm text-ink/70">Loading…</p> : null}
        {viewed ? (
          <div className="space-y-4 text-sm">
            <p className="text-ink/70">
              {formatDateTime(viewed.sent_at)} · to {viewed.audience_label} ·{" "}
              {CHANNEL_LABEL[viewed.channels]}
              {viewed.sent_by_name ? ` · by ${viewed.sent_by_name}` : ""}
            </p>
            <p className="whitespace-pre-line">{viewed.body}</p>
            <p className="font-medium">{deliveryText(viewed.delivery, viewed.channels)}</p>
            {viewed.failures.length ? (
              <div>
                <p className="font-medium">Not delivered:</p>
                <ul className="mt-1 space-y-1 text-ink/80">
                  {viewed.failures.map((f) => (
                    <li key={`${f.recipient_email}-${f.channel}`}>
                      <span className="font-semibold">
                        {f.recipient_name || f.recipient_email}
                      </span>{" "}
                      ({f.channel === "email" ? "email" : "WhatsApp"}): {f.error || "Unknown error"}
                    </li>
                  ))}
                </ul>
                <p className="mt-2 text-xs text-ink/60">
                  You can retry failed messages from the Notifications page.
                </p>
              </div>
            ) : null}
          </div>
        ) : null}
      </Modal>

      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}
