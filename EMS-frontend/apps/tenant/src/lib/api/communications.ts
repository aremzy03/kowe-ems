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
