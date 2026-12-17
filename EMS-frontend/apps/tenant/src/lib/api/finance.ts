import { track } from "@/lib/analytics";
import { apiFetch } from "@/lib/api/client";
import { fetchAllPages, fetchPage } from "@/lib/api/paginate";

export type FeeStructure = {
  id: string;
  name: string;
  class_level: string | null;
  class_level_name?: string | null;
  /** School order of the class (Nursery 1 before SS3), for sorting. */
  class_level_order?: number | null;
  term: string;
  term_name?: string;
  session_name?: string;
  amount: string;
  /** Billed to everyone on its own invoice, but never chased if unpaid. */
  is_optional: boolean;
  /** On at least one invoice: can't be deleted or switched optional/required. */
  is_billed?: boolean;
};

export type FeeBulkResult = { created: string[]; skipped: string[] };

export type InvoiceLineKind = "fee" | "adjustment" | "charge";

export type InvoiceLineItem = {
  id: string;
  kind?: InvoiceLineKind;
  kind_label?: string;
  fee_structure?: string | null;
  adjustment?: string | null;
  name?: string;
  /** Negative for a discount line. */
  amount?: string;
  added_by_name?: string | null;
  added_reason?: string;
  removed_at?: string | null;
  removed_by_name?: string | null;
  removed_reason?: string;
};

export type AdjustmentKind = "discount" | "scholarship" | "waiver";
export type AdjustmentMethod = "percent" | "fixed";
export type AdjustmentStatus = "proposed" | "approved" | "rejected" | "cancelled";

export type FeeAdjustment = {
  id: string;
  student: string;
  student_name: string;
  admission_number: string;
  term: string;
  term_label: string;
  kind: AdjustmentKind;
  kind_label: string;
  method: AdjustmentMethod;
  value: string;
  fee_structure: string | null;
  fee_name: string | null;
  description: string;
  reason: string;
  status: AdjustmentStatus;
  status_label: string;
  proposed_by_name: string | null;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string;
  created_at: string;
  /** Set once it is on an invoice. */
  applied: { invoice_id: string; amount: string } | null;
};

export type FeeAdjustmentInput = {
  student: string;
  term: string;
  kind: AdjustmentKind;
  method: AdjustmentMethod;
  value: string;
  fee_structure: string | null;
  reason: string;
};

export type UnbilledFee = {
  fee_structure_id: string;
  name: string;
  class_level_id: string | null;
  class_level_name: string | null;
  amount: string;
  students: number;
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
  /** A bursar's request that an admin reverse this receipt (item 10i). */
  pending_reversal?: {
    id: string;
    reason: string;
    requested_by_name: string | null;
    requested_by_id: string;
    created_at: string;
  } | null;
};

/** Overpayment carried to another invoice or refunded (item 10d). */
export type OverpaymentResolution = {
  id: string;
  kind: "credit" | "refund";
  kind_label: string;
  amount: string;
  refund_method: "" | "cash" | "bank_transfer" | "paystack";
  refund_method_label: string;
  refund_reference: string;
  reason: string;
  created_by_name: string | null;
  created_at: string;
  target_invoice: string | null;
  target_term_name: string | null;
  receipt_number: string | null;
};

export type OverpaidInvoiceRow = {
  invoice_id: string;
  student_id: string;
  student_name: string;
  admission_number: string;
  class_level_name: string | null;
  term_id: string;
  term_name: string;
  total_amount: string;
  amount_paid: string;
  overpaid_amount: string;
};

export type InvoiceOverpayment = {
  invoice_id: string;
  student_name: string;
  unresolved: string;
  targets: { invoice_id: string; term_name: string; total_amount: string; outstanding_amount: string }[];
  history: OverpaymentResolution[];
};

type MethodTotals = { cash: string; bank_transfer: string; paystack: string; total: string };

export type CollectionsReport = {
  from: string;
  to: string;
  totals: MethodTotals & { count: number };
  refunds_total: MethodTotals;
  cash_in_hand: string;
  by_day: (MethodTotals & { date: string; count: number })[];
  by_recorder: { name: string | null; cash: string; bank_transfer: string; count: number }[];
  payments: {
    id: string;
    invoice_id: string;
    paid_at: string;
    receipt_number: string | null;
    student_name: string;
    admission_number: string;
    term_name: string;
    method: "cash" | "bank_transfer" | "paystack";
    method_label: string;
    amount: string;
    recorded_by_name: string | null;
    reference: string;
  }[];
  refunds: {
    id: string;
    invoice_id: string;
    created_at: string;
    student_name: string;
    method_label: string;
    amount: string;
    reference: string;
    reason: string;
    recorded_by_name: string | null;
  }[];
};

export type StudentFeeHistory = {
  student: {
    id: string;
    name: string;
    admission_number: string;
    class_name: string | null;
    class_term_name: string | null;
  };
  guardians: {
    name: string;
    relationship: string;
    phone_number: string;
    has_account: boolean;
    is_primary_contact: boolean;
  }[];
  totals: { billed: string; paid: string; outstanding: string; credit: string };
  invoices: {
    id: string;
    term_id: string;
    term_name: string;
    total_amount: string;
    amount_paid: string;
    outstanding_amount: string;
    overpaid_amount: string;
    status: string;
    status_label: string;
  }[];
  payments: {
    id: string;
    invoice_id: string;
    term_name: string;
    amount: string;
    status: string;
    gateway: string;
    method: string | null;
    receipt_number: string | null;
    recorded_by_name: string | null;
    paid_at: string | null;
    created_at: string;
  }[];
};

export type Arrears = {
  before_term?: string;
  outstanding_total: string;
  invoice_count: number;
  student_count: number;
  by_term: { term_id: string; term_name: string; outstanding: string; invoice_count: number }[];
};

export type ReversalRequest = {
  id: string;
  payment: string;
  reason: string;
  status: "pending" | "approved" | "declined" | "withdrawn";
  status_label: string;
  requested_by_name: string | null;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string;
  created_at: string;
  payment_amount: string;
  receipt_number: string | null;
  method: string | null;
  invoice_id: string;
  student_name: string;
  term_name: string;
  paid_at: string | null;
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
  // Only parents use the `mine` route.
  track("receipt_downloaded", { as_role: mine ? "parent" : "staff" });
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

export type SettlementBank = { code: string; name: string };

export type AccountLookup = {
  account_name: string;
  account_number: string;
  bank_code: string;
  bank_name: string | null;
};

export type InvoiceListParams = {
  term?: string;
  class_level?: string;
  balance?: "outstanding";
  student?: string;
  /** Student name or admission number. */
  search?: string;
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
  /** One optional fee: the parent may leave it unpaid; it is never chased. */
  is_optional?: boolean;
  reference?: string;
  line_items?: InvoiceLineItem[];
  payments?: Payment[];
  /** Staff detail only. */
  removed_lines?: InvoiceLineItem[];
  cancelled_at?: string | null;
  cancelled_by_name?: string | null;
  cancel_reason?: string;
  overpayment_resolutions?: OverpaymentResolution[];
  created_at?: string;
};

function query(params: Record<string, string | undefined>) {
  const qs = new URLSearchParams(
    Object.entries(params).filter(([, v]) => Boolean(v)) as [string, string][],
  ).toString();
  return qs ? `?${qs}` : "";
}

export const financeApi = {
  feeStructures: {
    /** Every term's fees, or one term's with ``term``. */
    list: async (term?: string) => {
      return fetchAllPages<FeeStructure>(
        `/api/finance/fee-structures/${term ? `?term=${encodeURIComponent(term)}` : ""}`,
      );
    },
    /** One fee for many classes: one fee item per class; classes that already have it are skipped. */
    bulk: (body: { term: string; name: string; amount: string; is_optional: boolean; class_levels: string[] }) =>
      apiFetch<FeeBulkResult>("/api/finance/fee-structures/bulk/", { method: "POST", body, auth: true }),
    /** Classes with students this term, and those with no required fee (as the setup checklist counts). */
    coverage: (term: string) =>
      apiFetch<{ in_use: string[]; missing: string[] }>(
        `/api/finance/fee-structures/coverage/?term=${encodeURIComponent(term)}`,
        { auth: true },
      ),
    /** Bring another term's fees into ``to_term`` where it has none of that name for that class. */
    copy: (body: { from_term: string; to_term: string }) =>
      apiFetch<{ copied: number; already_there: number }>("/api/finance/fee-structures/copy/", {
        method: "POST",
        body,
        auth: true,
      }),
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
    /** Banks a school can settle to (Paystack's list, cached a day). Admin. */
    banks: () =>
      apiFetch<{ results: SettlementBank[] }>("/api/finance/banks/", { auth: true }).then(
        (data) => data.results,
      ),
    /** The name the bank holds for this account. Saves nothing. Admin. */
    lookup: (body: { bank_code: string; account_number: string }) =>
      apiFetch<AccountLookup>("/api/finance/payment-account/lookup/", {
        method: "POST",
        body,
        auth: true,
      }),
    save: (body: unknown) =>
      apiFetch("/api/finance/payment-account/", {
        method: "POST",
        body,
        auth: true,
      }),
    /** Admin asks the platform team to change the approved account. */
    requestChange: (reason: string) =>
      apiFetch("/api/finance/payment-account/change-request/", {
        method: "POST",
        body: { reason },
        auth: true,
      }),
    /** Keep the current account; also drops a replacement awaiting approval. */
    withdrawChange: () =>
      apiFetch("/api/finance/payment-account/change-request/", {
        method: "DELETE",
        auth: true,
      }),
  },
  generateInvoices: (body: unknown) =>
    apiFetch("/api/finance/invoices/generate/", {
      method: "POST",
      body,
      auth: true,
    }),
  /** Every matching invoice (all pages): only for short lists, e.g. one student's. */
  listInvoices: async (params?: InvoiceListParams) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params ?? {})) {
      if (value) search.set(key, String(value));
    }
    const qs = search.toString();
    return fetchAllPages<Invoice>(`/api/finance/invoices/${qs ? `?${qs}` : ""}`);
  },
  /** One page of the invoices table, filtered on the server. */
  invoicesPage: (params: InvoiceListParams & { page?: number }) =>
    fetchPage<Invoice>("/api/finance/invoices/", params),
  getInvoice: (id: string) =>
    apiFetch<Invoice>(`/api/finance/invoices/${id}/`, { auth: true }),
  /** Admin: cancel an invoice billed in error (no successful payments). */
  cancelInvoice: (id: string, reason: string) =>
    apiFetch<Invoice>(`/api/finance/invoices/${id}/cancel/`, {
      method: "POST",
      body: { reason },
      auth: true,
    }),
  addInvoiceLine: (id: string, body: { description: string; amount: string; reason: string }) =>
    apiFetch<Invoice>(`/api/finance/invoices/${id}/lines/`, { method: "POST", body, auth: true }),
  removeInvoiceLine: (id: string, lineId: string, reason: string) =>
    apiFetch<Invoice>(`/api/finance/invoices/${id}/lines/${lineId}/remove/`, {
      method: "POST",
      body: { reason },
      auth: true,
    }),
  /**
   * Fees not yet billed in a term. With class_level / arm it is exactly what
   * one Generate run for that class would bill (its preview); ``students`` is
   * how many distinct students that is.
   */
  unbilledFees: (term?: string, scope?: { class_level?: string; arm?: string }) => {
    const qs = new URLSearchParams(
      Object.entries({ term, ...scope }).filter(([, v]) => Boolean(v)) as [string, string][],
    ).toString();
    return apiFetch<{ term: { id: string; name: string } | null; results: UnbilledFee[]; students: number }>(
      `/api/finance/fee-structures/unbilled/${qs ? `?${qs}` : ""}`,
      { auth: true },
    );
  },
  /** Students placed in a term (or any student with all_terms=1), for admin and bursar. */
  searchStudents: (params: { term?: string; search?: string; all_terms?: "1" }) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => Boolean(v)) as [string, string][],
    );
    return apiFetch<{
      results: { id: string; name: string; admission_number: string; class_name: string }[];
    }>(`/api/finance/students/?${qs}`, { auth: true });
  },
  adjustments: {
    list: (params: { term?: string; status?: string; student?: string } = {}) => {
      const qs = new URLSearchParams(
        Object.entries(params).filter(([, v]) => Boolean(v)) as [string, string][],
      );
      return apiFetch<{ count: number; results: FeeAdjustment[] }>(
        `/api/finance/adjustments/?${qs}`,
        { auth: true },
      );
    },
    create: (body: FeeAdjustmentInput) =>
      apiFetch<FeeAdjustment>("/api/finance/adjustments/", { method: "POST", body, auth: true }),
    approve: (id: string) =>
      apiFetch<FeeAdjustment>(`/api/finance/adjustments/${id}/approve/`, { method: "POST", auth: true }),
    reject: (id: string, note: string) =>
      apiFetch<FeeAdjustment>(`/api/finance/adjustments/${id}/reject/`, {
        method: "POST",
        body: { note },
        auth: true,
      }),
    remove: (id: string, reason: string) =>
      apiFetch<FeeAdjustment>(`/api/finance/adjustments/${id}/remove/`, {
        method: "POST",
        body: { reason },
        auth: true,
      }),
  },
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
  /** One page of the payment ledger. */
  paymentsPage: (params: { invoice?: string; status?: string; term?: string; page?: number }) =>
    fetchPage<Payment>("/api/finance/payments/", params),
  getPayment: (id: string) =>
    apiFetch<Payment>(`/api/finance/payments/${id}/`, { auth: true }),
  myInvoices: async () => {
    return fetchAllPages<Invoice>("/api/finance/my-invoices/");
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
  /** One page of the finance audit log (newest first). */
  auditLogs: (params?: { action?: string; invoice?: string; payment?: string; page?: number }) =>
    fetchPage<FinanceAuditEntry>("/api/finance/audit-logs/", params ?? {}),
  // ---- Items 10d–10i ----
  overpayments: () =>
    apiFetch<{ count: number; total: string; results: OverpaidInvoiceRow[] }>(
      "/api/finance/overpayments/",
      { auth: true },
    ),
  invoiceOverpayment: (invoiceId: string) =>
    apiFetch<InvoiceOverpayment>(`/api/finance/invoices/${invoiceId}/overpayment/`, { auth: true }),
  creditOverpayment: (invoiceId: string, body: { target_invoice: string; amount: string; note?: string }) =>
    apiFetch<OverpaymentResolution>(`/api/finance/invoices/${invoiceId}/overpayment/credit/`, {
      method: "POST",
      body,
      auth: true,
    }),
  refundOverpayment: (
    invoiceId: string,
    body: { amount: string; method: string; reference: string; reason: string },
  ) =>
    apiFetch<OverpaymentResolution>(`/api/finance/invoices/${invoiceId}/overpayment/refund/`, {
      method: "POST",
      body,
      auth: true,
    }),
  collectionsReport: (from: string, to: string) =>
    apiFetch<CollectionsReport>(`/api/finance/reports/collections/${query({ from, to })}`, { auth: true }),
  studentFees: (studentId: string) =>
    apiFetch<StudentFeeHistory>(`/api/finance/students/${studentId}/fees/`, { auth: true }),
  arrears: (term?: string) =>
    apiFetch<Arrears>(`/api/finance/dashboard/arrears/${query({ term })}`, { auth: true }),
  sendReceipt: (paymentId: string) =>
    apiFetch<{ detail: string; recipients: number }>(`/api/finance/payments/${paymentId}/send-receipt/`, {
      method: "POST",
      body: {},
      auth: true,
    }),
  requestReversal: (paymentId: string, reason: string) =>
    apiFetch<ReversalRequest>(`/api/finance/payments/${paymentId}/reversal-request/`, {
      method: "POST",
      body: { reason },
      auth: true,
    }),
  withdrawReversalRequest: (paymentId: string) =>
    apiFetch<ReversalRequest>(`/api/finance/payments/${paymentId}/reversal-request/`, {
      method: "DELETE",
      auth: true,
    }),
  reversalRequests: (status?: string) =>
    apiFetch<{ count: number; results: ReversalRequest[] }>(
      `/api/finance/reversal-requests/${query({ status, page_size: "100" })}`,
      { auth: true },
    ),
  approveReversalRequest: (id: string, note: string) =>
    apiFetch<ReversalRequest>(`/api/finance/reversal-requests/${id}/approve/`, {
      method: "POST",
      body: { note },
      auth: true,
    }),
  declineReversalRequest: (id: string, note: string) =>
    apiFetch<ReversalRequest>(`/api/finance/reversal-requests/${id}/decline/`, {
      method: "POST",
      body: { note },
      auth: true,
    }),
  collectionsDashboard: (term: string) =>
    apiFetch(
      `/api/finance/dashboard/collections/?term=${encodeURIComponent(term)}`,
      { auth: true },
    ),
};

// ---- Fees owed and reminders (admin + bursar) ----

export type DefaulterGuardian = {
  guardian_id: string;
  user_id: string | null;
  name: string;
  relationship: string;
  phone: string;
  email: string;
  is_primary: boolean;
  can_email: boolean;
  can_whatsapp: boolean;
};

export type DefaulterRow = {
  invoice_id: string;
  student_id: string;
  student_name: string;
  admission_number: string;
  class_level_id: string | null;
  class_level_name: string;
  class_name: string;
  /** Fees on this invoice, e.g. "Tuition" or "School Uniform". */
  fee_names?: string;
  invoice_total: string;
  amount_paid: string;
  balance: string;
  status: "unpaid" | "partially_paid" | "paid";
  last_payment_at: string | null;
  last_reminded_at: string | null;
  reminder_available_at: string | null;
  guardians: DefaulterGuardian[];
  reachable: boolean;
};

export type DefaultersResponse = {
  term: { id: string; label: string; is_active: boolean };
  results: DefaulterRow[];
  by_class: { class_level_name: string; students: number; balance: string }[];
  totals: { students: number; balance: string; unreachable: number };
  cooldown_days: number;
};

export type DefaulterFilters = {
  term?: string;
  class_level?: string;
  arm?: string;
  min_balance?: string;
  search?: string;
};

export type ReminderChannel = "email" | "whatsapp" | "both";

export type ReminderPlan = {
  dry_run: boolean;
  messages: number;
  guardians: number;
  students: number;
  by_channel: Partial<Record<"email" | "whatsapp", number>>;
  skipped: {
    paid: number;
    no_guardian: number;
    no_account: number;
    no_phone: number;
    cooldown: number;
    /** The parent turned this channel off on their account page (item 12g). */
    opted_out?: number;
  };
  cooldown_days: number;
  detail?: string;
};

export const defaultersApi = {
  list: (filters: DefaulterFilters) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) {
      if (value) search.set(key, value);
    }
    const qs = search.toString();
    return apiFetch<DefaultersResponse>(`/api/finance/defaulters/${qs ? `?${qs}` : ""}`, {
      auth: true,
    });
  },
  /** dry_run: what would be sent, without sending. */
  remind: (body: { term: string; invoice_ids: string[]; channel: ReminderChannel; dry_run: boolean }) =>
    apiFetch<ReminderPlan>("/api/finance/defaulters/remind/", {
      method: "POST",
      body,
      auth: true,
    }),
};
