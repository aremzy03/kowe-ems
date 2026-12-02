import { apiFetch } from "@/lib/api/client";
import { fetchAllPages } from "@/lib/api/paginate";
import type { Paginated } from "@/lib/api/academics";

function unwrapList<T>(data: Paginated<T> | T[]): T[] {
  return Array.isArray(data) ? data : (data.results ?? []);
}

export type FeeStructure = {
  id: string;
  name: string;
  class_level: string | null;
  class_level_name?: string | null;
  term: string;
  term_name?: string;
  session_name?: string;
  amount: string;
};

export type InvoiceLineItem = {
  id: string;
  fee_structure?: string;
  name?: string;
  amount?: string;
};

export type Payment = {
  id: string;
  invoice?: string;
  student?: string;
  student_name?: string;
  admission_number?: string;
  term?: string;
  term_name?: string;
  session_name?: string;
  amount: string;
  reference: string;
  status: string;
  gateway: string;
  method?: string | null;
  initiated_by?: string | null;
  initiated_by_email?: string | null;
  recorded_by?: string | null;
  recorded_by_email?: string | null;
  notes?: string;
  /** Part of this payment that took the invoice above its total. */
  overpayment_amount?: string;
  reversed_at?: string | null;
  reversal_reason?: string;
  /** RCT-<year>-<n>; set once the payment has succeeded. */
  receipt_number?: string | null;
  paid_at?: string | null;
  created_at?: string;
};

export type GatewayCheckResult = {
  outcome: "paid" | "failed" | "abandoned" | "pending" | "mismatch" | "already_paid";
  gateway_status: string;
  message: string;
  payment: Payment;
};

export type VerifyReceipt = { payment_id: string; receipt_number: string; amount: string };

export type ManualPaymentResult = {
  payment_id: string;
  receipt_number: string | null;
  reference: string;
  amount: string;
  invoice: string;
  invoice_status: string;
  replayed: boolean;
};

/** PDF bytes for a receipt (staff route, or the parent route with `mine`). */
async function receiptPdf(paymentId: string, mine = false): Promise<Blob> {
  const path = mine
    ? `/api/finance/my-payments/${paymentId}/receipt/`
    : `/api/finance/payments/${paymentId}/receipt/`;
  // DRF only advertises JSON, so a strict application/pdf Accept gets 406.
  const bytes = await apiFetch<ArrayBuffer>(path, { auth: true, headers: { Accept: "*/*" } });
  return new Blob([bytes], { type: "application/pdf" });
}

export type FinanceAuditEntry = {
  id: string;
  action: string;
  actor: string | null;
  actor_email: string | null;
  actor_name?: string | null;
  invoice_id: string | null;
  payment_id: string | null;
  amount: string | null;
  details: Record<string, string | null>;
  created_at: string;
};

export type Invoice = {
  id: string;
  student?: string;
  student_name?: string;
  admission_number?: string;
  term?: string;
  term_name?: string;
  session_name?: string;
  total_amount?: string;
  amount_paid?: string;
  outstanding_amount?: string;
  overpaid_amount?: string;
  amount_due?: string;
  status?: string;
  reference?: string;
  line_items?: InvoiceLineItem[];
  payments?: Payment[];
  created_at?: string;
};

export const financeApi = {
  feeStructures: {
    list: async () => {
      const data = await apiFetch<Paginated<FeeStructure> | FeeStructure[]>(
        "/api/finance/fee-structures/",
        { auth: true },
      );
      return unwrapList(data);
    },
    create: (body: unknown) =>
      apiFetch<FeeStructure>("/api/finance/fee-structures/", {
        method: "POST",
        body,
        auth: true,
      }),
    update: (id: string, body: Partial<FeeStructure>) =>
      apiFetch<FeeStructure>(`/api/finance/fee-structures/${id}/`, {
        method: "PATCH",
        body,
        auth: true,
      }),
    remove: (id: string) =>
      apiFetch(`/api/finance/fee-structures/${id}/`, {
        method: "DELETE",
        auth: true,
      }),
  },
  paymentAccount: {
    get: () => apiFetch("/api/finance/payment-account/", { auth: true }),
    save: (body: unknown) =>
      apiFetch("/api/finance/payment-account/", {
        method: "POST",
        body,
        auth: true,
      }),
  },
  generateInvoices: (body: unknown) =>
    apiFetch("/api/finance/invoices/generate/", {
      method: "POST",
      body,
      auth: true,
    }),
  listInvoices: async (params?: { term?: string; class_level?: string }) => {
    const search = new URLSearchParams();
    if (params?.term) search.set("term", params.term);
    if (params?.class_level) search.set("class_level", params.class_level);
    const qs = search.toString();
    return fetchAllPages<Invoice>(`/api/finance/invoices/${qs ? `?${qs}` : ""}`);
  },
  getInvoice: (id: string) =>
    apiFetch<Invoice>(`/api/finance/invoices/${id}/`, { auth: true }),
  listPayments: async (params?: {
    invoice?: string;
    status?: string;
    term?: string;
  }) => {
    const search = new URLSearchParams();
    if (params?.invoice) search.set("invoice", params.invoice);
    if (params?.status) search.set("status", params.status);
    if (params?.term) search.set("term", params.term);
    const qs = search.toString();
    return fetchAllPages<Payment>(`/api/finance/payments/${qs ? `?${qs}` : ""}`);
  },
  getPayment: (id: string) =>
    apiFetch<Payment>(`/api/finance/payments/${id}/`, { auth: true }),
  myInvoices: async () => {
    const data = await apiFetch<Paginated<Invoice> | Invoice[]>(
      "/api/finance/my-invoices/",
      { auth: true },
    );
    return unwrapList(data);
  },
  initializePayment: (body: unknown) =>
    apiFetch<{ authorization_url?: string; reference?: string }>(
      "/api/finance/payments/initialize/",
      { method: "POST", body, auth: true },
    ),
  verifyPayment: (body: unknown) =>
    apiFetch<{ payment_status?: string; receipts?: VerifyReceipt[] }>("/api/finance/payments/verify/", {
      method: "POST",
      body,
      auth: true,
    }),
  receiptPdf,
  /** Admin/bursar: ask Paystack about a pending (or failed) online payment. */
  checkGateway: (id: string) =>
    apiFetch<GatewayCheckResult>(`/api/finance/payments/${id}/check-gateway/`, {
      method: "POST",
      body: {},
      auth: true,
    }),
  /** Parent: the same Paystack check on their own payment attempt. */
  checkMyPayment: (id: string) =>
    apiFetch<GatewayCheckResult>(`/api/finance/my-payments/${id}/check/`, {
      method: "POST",
      body: {},
      auth: true,
    }),
  manualPayment: (body: unknown) =>
    apiFetch<ManualPaymentResult>("/api/finance/payments/manual/", {
      method: "POST",
      body,
      auth: true,
    }),
  /** Admin only: void a manual receipt recorded in error. */
  reversePayment: (id: string, reason: string) =>
    apiFetch<Payment>(`/api/finance/payments/${id}/reverse/`, {
      method: "POST",
      body: { reason },
      auth: true,
    }),
  auditLogs: async (params?: { action?: string; invoice?: string; payment?: string }) => {
    const search = new URLSearchParams();
    if (params?.action) search.set("action", params.action);
    if (params?.invoice) search.set("invoice", params.invoice);
    if (params?.payment) search.set("payment", params.payment);
    search.set("page_size", "200");
    const data = await apiFetch<Paginated<FinanceAuditEntry> | FinanceAuditEntry[]>(
      `/api/finance/audit-logs/?${search}`,
      { auth: true },
    );
    return unwrapList(data);
  },
  collectionsDashboard: (term: string) =>
    apiFetch(
      `/api/finance/dashboard/collections/?term=${encodeURIComponent(term)}`,
      { auth: true },
    ),
};
