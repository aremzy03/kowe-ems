import { apiFetch } from "@/lib/api/client";
import { fetchPage } from "@/lib/api/paginate";

export type PlatformTenant = {
  id: string;
  school_name: string;
  schema_name: string;
  slug: string;
  primary_domain: string | null;
  is_active: boolean;
  /** How the school was made: by the platform team, or by its owner at kowe.app/start. */
  created_via: TenantCreatedVia;
  created_at: string;
  /** Nigerian state, shown in kowe.app's name search; "" when not set. */
  state: string;
};

export type TenantCreatedVia = "platform" | "self_serve";

export type PlatformTenantList = {
  count: number;
  /** Parent domain new schools are created under (``{slug}.{root_domain}``). */
  root_domain?: string;
  results: PlatformTenant[];
};

export type PlatformTenantDetail = PlatformTenant & {
  schema_ready: boolean;
  /** Active memberships by role: admin, teacher, bursar, parent. */
  members: Partial<Record<"admin" | "teacher" | "bursar" | "parent", number>>;
  student_count: number;
  admins: { email: string; name: string; is_active: boolean; joined_at: string }[];
  pending_admin_invites: { email: string; created_at: string; expires_at: string }[];
  payment_account: {
    bank_name: string;
    account_number: string;
    account_name: string;
    approval_status: PaymentAccountStatus;
    approved_at: string | null;
  } | null;
  revenue: { gross_amount: string; commission_amount: string; transaction_count: number };
  last_webhook_at: string | null;
  domains: { domain: string; is_primary: boolean }[];
  can_delete: boolean;
  /** Set when the school is leaving: the day it is deleted. */
  deletion_due_on: string | null;
  delete_blocked_reason: string | null;
  history: {
    action: string;
    label: string;
    actor_email: string;
    details: Record<string, string | null>;
    created_at: string;
  }[];
};

/** Re-verification the API requires before an address change or delete. */
export type StepUp = { confirm_slug: string; password: string; totp_code?: string };

export type CreateTenantInput = { school_name: string; slug: string; admin_email: string; state?: string };

export type PlatformWebhookLog = {
  id: string;
  received_at: string;
  signature_valid: boolean;
  event: string;
  reference: string;
  subaccount_code: string;
  school_name: string | null;
  outcome: string;
  error_message: string;
  payload_preview: string;
};

export type PlatformWebhookList = {
  count: number;
  results: PlatformWebhookLog[];
};

/** One page of schools, with ``search`` on name, slug or schema. */
export async function fetchTenants(
  params: { search?: string; page?: number; created_via?: TenantCreatedVia } = {},
) {
  return fetchPage<PlatformTenant, { root_domain: string }>("/api/platform/tenants/", params);
}

export async function fetchTenant(id: string) {
  return apiFetch<PlatformTenantDetail>(`/api/platform/tenants/${encodeURIComponent(id)}/`, {
    auth: true,
    scope: "platform",
  });
}

/** Creates the schema, runs migrations and emails the first admin. Takes a few seconds. */
export async function createTenant(input: CreateTenantInput) {
  return apiFetch<PlatformTenant & { invite_sent: boolean }>("/api/platform/tenants/", {
    method: "POST",
    body: input,
    auth: true,
    scope: "platform",
  });
}

export async function updateTenant(
  id: string,
  changes: { school_name?: string; state?: string; is_active?: boolean },
) {
  return apiFetch<PlatformTenantDetail>(`/api/platform/tenants/${encodeURIComponent(id)}/`, {
    method: "PATCH",
    body: changes,
    auth: true,
    scope: "platform",
  });
}

export async function inviteTenantAdmin(id: string, email: string) {
  return apiFetch<{ email: string; expires_at: string; invite_sent: boolean }>(
    `/api/platform/tenants/${encodeURIComponent(id)}/admin-invites/`,
    { method: "POST", body: { email }, auth: true, scope: "platform" },
  );
}

export async function changeTenantAddress(
  id: string,
  input: StepUp & { new_slug: string; keep_old_address: boolean },
) {
  return apiFetch<PlatformTenantDetail>(
    `/api/platform/tenants/${encodeURIComponent(id)}/change-address/`,
    { method: "POST", body: input, auth: true, scope: "platform" },
  );
}

/** The school is leaving: delete it on `due_on` (YYYY-MM-DD, at most 90 days away). */
export async function scheduleTenantDeletion(id: string, input: StepUp & { due_on: string }) {
  return apiFetch<PlatformTenantDetail>(
    `/api/platform/tenants/${encodeURIComponent(id)}/scheduled-deletion/`,
    { method: "POST", body: input, auth: true, scope: "platform" },
  );
}

export async function cancelTenantDeletion(id: string) {
  return apiFetch<PlatformTenantDetail>(
    `/api/platform/tenants/${encodeURIComponent(id)}/scheduled-deletion/`,
    { method: "DELETE", auth: true, scope: "platform" },
  );
}

/** Permanently deletes an inactive school now. */
export async function deleteTenant(id: string, input: StepUp) {
  return apiFetch<{ detail: string; school_name: string; schema_name: string; address: string }>(
    `/api/platform/tenants/${encodeURIComponent(id)}/delete/`,
    { method: "POST", body: input, auth: true, scope: "platform" },
  );
}

/** One page of webhook deliveries, newest first. */
export async function fetchWebhookLogs(params: { page?: number } = {}) {
  return fetchPage<PlatformWebhookLog>("/api/platform/webhooks/", params);
}

/** Settlement bank account a school submitted (audit C-2 approval flow). */
export type PaymentAccountStatus = "pending_approval" | "approved";

export type PlatformPaymentAccount = {
  schema_name: string;
  school_name: string;
  id: string;
  subaccount_code: string;
  bank_name: string;
  /** Masked (``****1234``); empty when only older data without digits exists. */
  account_number: string;
  /** Name registered at the bank, resolved by Paystack. */
  account_name: string;
  approval_status: PaymentAccountStatus;
  submitted_by: string | null;
  created_at: string;
  approved_at: string | null;
  /** Set when the school asked to change this (approved) account. */
  change_requested_at?: string | null;
  change_request_note?: string;
  change_requested_by?: string | null;
  /** Set once released: the school may submit new details while this account stays on. */
  change_released_at?: string | null;
  /** On a pending account: the live account it takes over from when approved. */
  replaces?: { bank_name: string; account_number: string; account_name: string } | null;
};

export type PlatformPaymentAccountList = {
  count: number;
  results: PlatformPaymentAccount[];
};

/** One page of settlement accounts across schools. */
export async function fetchPaymentAccounts(
  params: { status?: PaymentAccountStatus; change_requested?: boolean; page?: number } = {},
) {
  return fetchPage<PlatformPaymentAccount>("/api/platform/payment-accounts/", params);
}

export async function approvePaymentAccount(schemaName: string) {
  return apiFetch<PlatformPaymentAccount>(
    `/api/platform/payment-accounts/${encodeURIComponent(schemaName)}/approve/`,
    { method: "POST", auth: true, scope: "platform" },
  );
}

/** Let a school that asked for a change submit new details. Its current account stays on. */
export async function releasePaymentAccount(schemaName: string) {
  return apiFetch<{ detail: string }>(
    `/api/platform/payment-accounts/${encodeURIComponent(schemaName)}/release/`,
    { method: "POST", auth: true, scope: "platform" },
  );
}

export async function rejectPaymentAccount(schemaName: string, reason: string) {
  return apiFetch<{ detail: string }>(
    `/api/platform/payment-accounts/${encodeURIComponent(schemaName)}/reject/`,
    { method: "POST", body: { reason }, auth: true, scope: "platform" },
  );
}
