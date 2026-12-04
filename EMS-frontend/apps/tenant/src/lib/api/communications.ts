import { apiFetch } from "@/lib/api/client";
import type { Paginated } from "@/lib/api/academics";

function unwrapList<T>(data: Paginated<T> | T[]): T[] {
  return Array.isArray(data) ? data : (data.results ?? []);
}

export type NotificationStatus = "queued" | "sent" | "failed";
export type NotificationChannel = "email" | "whatsapp";
export type NotificationTrigger =
  | "invoice_generated"
  | "payment_confirmed"
  | "result_published"
  | "fee_reminder"
  | "announcement";

export type NotificationLog = {
  id: string;
  recipient: string;
  recipient_email: string;
  recipient_name: string;
  channel: NotificationChannel;
  trigger_type: NotificationTrigger;
  status: NotificationStatus;
  related_object_id: string;
  error_message: string | null;
  sent_at: string | null;
  created_at: string;
};

export type NotificationListParams = {
  status?: NotificationStatus;
  trigger_type?: NotificationTrigger;
  channel?: NotificationChannel;
  created_from?: string;
  created_to?: string;
};

function listPath(params?: NotificationListParams): string {
  const search = new URLSearchParams();
  if (params?.status) search.set("status", params.status);
  if (params?.trigger_type) search.set("trigger_type", params.trigger_type);
  if (params?.channel) search.set("channel", params.channel);
  if (params?.created_from) search.set("created_from", params.created_from);
  if (params?.created_to) search.set("created_to", params.created_to);
  const qs = search.toString();
  return qs
    ? `/api/communications/notifications/?${qs}`
    : "/api/communications/notifications/";
}

export const communicationsApi = {
  notifications: {
    list: async (params?: NotificationListParams) => {
      const data = await apiFetch<Paginated<NotificationLog> | NotificationLog[]>(
        listPath(params),
        { auth: true },
      );
      return unwrapList(data);
    },
    resend: (id: string) =>
      apiFetch<NotificationLog>(
        `/api/communications/notifications/${id}/resend/`,
        { method: "POST", auth: true },
      ),
    /** Rows still queued past the cut-off: the background sender is probably down. */
    stuck: () =>
      apiFetch<{ count: number; oldest: string | null; stuck_after_minutes: number }>(
        "/api/communications/notifications/stuck/",
        { auth: true },
      ),
  },
};

export type AnnouncementAudience = "school" | "class_level" | "arm";
export type AnnouncementChannels = "portal" | "email" | "whatsapp" | "both";
export type ChannelDelivery = { queued: number; sent: number; failed: number };

export type ParentAnnouncement = {
  id: string;
  title: string;
  body: string;
  audience: AnnouncementAudience;
  audience_label: string;
  term: { id: string; label: string };
  sent_at: string;
};

export type Announcement = ParentAnnouncement & {
  class_level: string | null;
  arm: string | null;
  channels: AnnouncementChannels;
  sent_by_name: string | null;
  recipient_count: number;
  delivery: Partial<Record<"email" | "whatsapp", ChannelDelivery>>;
};

export type AnnouncementDetail = Announcement & {
  failures: {
    recipient_name: string;
    recipient_email: string;
    channel: "email" | "whatsapp";
    error: string;
  }[];
};

export type AnnouncementDraft = {
  title: string;
  body: string;
  audience: AnnouncementAudience;
  class_level?: string;
  arm?: string;
  channels: AnnouncementChannels;
};

export type AnnouncementPlan = {
  students: number;
  guardians: number;
  messages: number;
  by_channel: Partial<Record<"email" | "whatsapp", number>>;
  skipped: { no_guardian: number; no_account: number; no_phone: number };
};

export const announcementsApi = {
  list: () =>
    apiFetch<{ results: Announcement[] }>("/api/communications/announcements/", {
      auth: true,
    }).then((d) => d.results),
  detail: (id: string) =>
    apiFetch<AnnouncementDetail>(`/api/communications/announcements/${id}/`, { auth: true }),
  preview: (draft: AnnouncementDraft) =>
    apiFetch<AnnouncementPlan & { dry_run: true }>("/api/communications/announcements/", {
      method: "POST",
      auth: true,
      body: { ...draft, dry_run: true },
    }),
  send: (draft: AnnouncementDraft) =>
    apiFetch<AnnouncementPlan & { announcement: Announcement }>(
      "/api/communications/announcements/",
      { method: "POST", auth: true, body: draft },
    ),
  mine: () =>
    apiFetch<{ results: ParentAnnouncement[] }>("/api/communications/my-announcements/", {
      auth: true,
    }).then((d) => d.results),
};

// ---------------------------------------------------------------------------
// Parent invites (/api/communications/parent-invites/, admin only)
// ---------------------------------------------------------------------------

export type InviteChannel = "whatsapp" | "email";
export type InviteState = "linked" | "invited" | "failed" | "no_contact" | "not_invited";
export type InviteCounts = Record<InviteState, number>;

export type InviteSummary = {
  term: { id: string; name: string } | null;
  totals: InviteCounts & { students: number };
  classes: (InviteCounts & { arm_id: string; class_name: string; students: number })[];
};

export type InviteStudent = { id: string; name: string; class_name: string; guardian_id?: string };

export type InvitePlan = {
  term: { id: string; name: string } | null;
  groups: {
    channel: InviteChannel;
    to: string;
    parent_name: string;
    guardian_ids: string[];
    students: InviteStudent[];
  }[];
  no_contact: InviteStudent[];
  invalid: (InviteStudent & { reason: string })[];
  already_linked: number;
  recently_invited: InviteStudent[];
  totals: {
    messages: number;
    whatsapp: number;
    email: number;
    students: number;
    no_contact: number;
    invalid: number;
    already_linked: number;
    recently_invited: number;
  };
};

export type InviteSendBody = {
  class_arm_ids?: string[];
  channels?: InviteChannel[];
  resend?: boolean;
};

export type InviteBatch = {
  batch: string;
  channel: InviteChannel | "print";
  to: string;
  parent_name: string;
  created_at: string;
  sent_at: string | null;
  sent_by: string | null;
  error_message: string | null;
  status: "queued" | "sent" | "failed" | "cancelled";
  students: (InviteStudent & { status: string })[];
};

const INVITES = "/api/communications/parent-invites/";

export const parentInvitesApi = {
  summary: () => apiFetch<InviteSummary>(`${INVITES}summary/`, { auth: true }),
  preview: (body: InviteSendBody) =>
    apiFetch<InvitePlan>(`${INVITES}preview/`, { method: "POST", body, auth: true }),
  send: (body: InviteSendBody) =>
    apiFetch<InvitePlan & { batches: string[] }>(`${INVITES}send/`, {
      method: "POST",
      body,
      auth: true,
    }),
  list: (page = 1) =>
    apiFetch<{ count: number; page: number; page_size: number; results: InviteBatch[] }>(
      `${INVITES}?page=${page}`,
      { auth: true },
    ),
  resend: (batch: string) =>
    apiFetch<{ batch: string; status: string }>(`${INVITES}${batch}/resend/`, {
      method: "POST",
      auth: true,
    }),
  /** Printable code slips. Records a printed invite for each student. */
  slipsPdf: async (params: { classArmIds?: string[]; onlyWithoutContact?: boolean }) => {
    const { TENANT_API_URL } = await import("@/lib/api/config");
    const { getAccessToken } = await import("@/lib/auth/token-store");
    const { getTenantSlug } = await import("@/lib/api/tenant");
    const slug = getTenantSlug();
    if (!slug) throw new Error("Tenant identification required");
    const search = new URLSearchParams();
    if (params.classArmIds?.length) search.set("class_arm_ids", params.classArmIds.join(","));
    if (params.onlyWithoutContact) search.set("only_without_contact", "true");
    const token = getAccessToken();
    const res = await fetch(`${TENANT_API_URL}${INVITES}slips.pdf?${search.toString()}`, {
      credentials: "include",
      headers: {
        Accept: "*/*",
        "X-Tenant-Slug": slug,
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    });
    if (!res.ok) {
      const data = (await res.json().catch(() => null)) as { detail?: string } | null;
      throw new Error(data?.detail ?? `Printing slips failed (${res.status})`);
    }
    return res.blob();
  },
};
