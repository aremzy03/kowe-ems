import { ANALYTICS_NOTICE_VERSION } from "@/lib/analytics";
import { apiFetch } from "@/lib/api/client";
import { setCsrfToken } from "@/lib/api/csrf";
import {
  clearSchoolSession,
  isSchoolRole,
  setAccessToken,
  setPreAuthToken,
  setRole,
  type SchoolRole,
} from "@/lib/auth/token-store";

/** Roles the API can return; "platform_admin" only off a school host. */
export type ApiRole = SchoolRole | "platform_admin";

/** Shown when a platform account signs in to the school app. */
export const NOT_A_SCHOOL_ACCOUNT =
  "This account can't sign in to a school. Use your school account.";

export type MeResponse = {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  role: ApiRole | null;
  membership_id: string | null;
  is_active: boolean;
  tenant_schema: string;
  tenant_slug: string | null;
  school_name: string | null;
  /** The answer to the analytics prompt. null: not asked yet, which counts as no. */
  analytics_consent: boolean | null;
};

export type LoginResponse = {
  access?: string;
  role?: ApiRole;
  requires_2fa?: boolean;
  pre_auth_token?: string;
  enrollment_required?: boolean;
  csrfToken?: string;
  me?: MeResponse;
};

export function displayNameFromMe(me: MeResponse): string {
  const full = `${me.first_name ?? ""} ${me.last_name ?? ""}`.trim();
  return full || me.email || "User";
}

export function schoolNameFromMe(me: MeResponse): string {
  return (me.school_name ?? "").trim() || "School";
}

/** In-app homes for school roles. */
export type RoleHome = "/admin" | "/teacher" | "/bursar" | "/parent";

export const ROLE_HOME: Record<SchoolRole, RoleHome> =
  {
    admin: "/admin",
    teacher: "/teacher",
    bursar: "/bursar",
    parent: "/parent",
  };

/** After school-app login/2FA: go to ?next= (same-origin path) or the role's home. */
export function navigateAfterAuth(
  role: SchoolRole,
  router: { push: (href: string) => void },
  next?: string | null,
): void {
  const dest =
    next && next.startsWith("/") && !next.startsWith("//")
      ? next
      : ROLE_HOME[role];
  router.push(dest);
}

export async function login(
  email: string,
  password: string,
): Promise<LoginResponse> {
  return apiFetch<LoginResponse>("/api/auth/login/", {
    method: "POST",
    body: { email, password },
    auth: false,
    scope: "tenant",
  });
}

export async function verify2fa(
  pre_auth_token: string,
  totp_code: string,
): Promise<LoginResponse> {
  return apiFetch<LoginResponse>("/api/auth/2fa/verify/", {
    method: "POST",
    body: { pre_auth_token, totp_code },
    auth: false,
    scope: "tenant",
  });
}

export async function enroll2fa(preAuthToken: string): Promise<{
  secret: string;
  config_url: string;
  qr_code: string;
}> {
  return apiFetch("/api/auth/2fa/enroll/", {
    method: "POST",
    body: {},
    auth: true,
    accessToken: preAuthToken,
    scope: "tenant",
  });
}

export async function confirmEnroll2fa(
  preAuthToken: string,
  totp_code: string,
): Promise<LoginResponse> {
  return apiFetch<LoginResponse>("/api/auth/2fa/enroll/confirm/", {
    method: "POST",
    body: { totp_code, issue_tokens: true },
    auth: true,
    accessToken: preAuthToken,
    scope: "tenant",
  });
}

/** Set your own name (shared by every school you belong to). */
export async function updateMyProfile(body: { first_name?: string; last_name?: string }) {
  return apiFetch<MeResponse>("/api/auth/me/", {
    method: "PATCH",
    body,
    auth: true,
    scope: "tenant",
  });
}

/** Accept, decline or withdraw. The server keeps a dated record of each answer. */
export async function saveAnalyticsConsent(granted: boolean) {
  return apiFetch<Pick<MeResponse, "analytics_consent">>("/api/auth/analytics-consent/", {
    method: "PUT",
    body: { granted, notice_version: ANALYTICS_NOTICE_VERSION },
    auth: true,
    scope: "tenant",
  });
}

/** Emails a reset link to the school subdomain. Always succeeds (no account probing). */
export async function requestPasswordReset(email: string) {
  return apiFetch<{ detail: string }>("/api/auth/password/reset/", {
    method: "POST",
    body: { email },
    auth: false,
    scope: "tenant",
    skipRefresh: true,
  });
}

export async function confirmPasswordReset(uid: string, token: string, new_password: string) {
  return apiFetch<{ detail: string }>("/api/auth/password/reset/confirm/", {
    method: "POST",
    body: { uid, token, new_password },
    auth: false,
    scope: "tenant",
    skipRefresh: true,
  });
}

/** Signs you out everywhere (the API revokes every refresh token). */
export async function changePassword(current_password: string, new_password: string) {
  return apiFetch<{ detail: string }>("/api/auth/password/change/", {
    method: "POST",
    body: { current_password, new_password },
    auth: true,
    scope: "tenant",
  });
}

/** Erases your own account at every school. The API re-checks the password. */
export async function deleteMyAccount(password: string, totp_code: string) {
  return apiFetch<{ detail: string }>("/api/auth/delete-account/", {
    method: "POST",
    body: { password, totp_code },
    auth: true,
    scope: "tenant",
  });
}

export type TwoFactorStatus = {
  enrolled: boolean;
  enrolled_at: string | null;
  last_used_at: string | null;
  /** Admins and bursars use two-factor sign-in. */
  applies_to_role: boolean;
  /** This server currently asks for the code at sign-in. */
  enforced: boolean;
};

export type TwoFactorSetup = {
  secret: string;
  config_url: string;
  qr_code: string;
};

export async function twoFactorStatus(): Promise<TwoFactorStatus> {
  return apiFetch<TwoFactorStatus>("/api/auth/2fa/status/", { auth: true, scope: "tenant" });
}

/** Start a new authenticator setup. The current app keeps working until confirmed. */
export async function startTwoFactorReenroll(current_password: string, totp_code?: string) {
  return apiFetch<TwoFactorSetup>("/api/auth/2fa/reenroll/", {
    method: "POST",
    body: { current_password, totp_code: totp_code ?? "" },
    auth: true,
    scope: "tenant",
  });
}

export async function confirmTwoFactorReenroll(totp_code: string) {
  return apiFetch<TwoFactorStatus>("/api/auth/2fa/reenroll/confirm/", {
    method: "POST",
    body: { totp_code },
    auth: true,
    scope: "tenant",
  });
}

export async function me(): Promise<MeResponse> {
  return apiFetch<MeResponse>("/api/auth/me/", {
    auth: true,
    scope: "tenant",
  });
}

export async function refresh(): Promise<{ access: string } | null> {
  try {
    return await apiFetch<{ access: string }>("/api/auth/refresh/", {
      method: "POST",
      body: {},
      auth: false,
      scope: "tenant",
      skipRefresh: true,
    });
  } catch {
    return null;
  }
}

export async function logout(): Promise<void> {
  try {
    await apiFetch("/api/auth/logout/", {
      method: "POST",
      body: {},
      auth: true,
      scope: "tenant",
      skipRefresh: true,
    });
  } finally {
    clearSchoolSession();
  }
}

export type AcceptInvitePayload = {
  token: string;
  password: string;
  first_name: string;
  last_name: string;
};

export type AcceptInviteResponse = {
  detail: string;
  created_user: boolean;
  /** Login-shaped: a full session, or the 2FA hand-off for admin/bursar. */
  session: LoginResponse | null;
};

export async function acceptInvite(payload: AcceptInvitePayload) {
  return apiFetch<AcceptInviteResponse>("/api/memberships/invites/accept/", {
    method: "POST",
    body: payload,
    auth: false,
    scope: "tenant",
  });
}

/** Session from the self-serve signup hand-off, plus the school's name. */
export type HandoffResponse = LoginResponse & { school_name?: string };

/**
 * Spend the one-time ticket kowe.app/start put in the /welcome link
 * (EMS-Self-Serve-Signup-Playbook.md, D9). A refused ticket is a 400 whose
 * body may carry the owner's ``email`` for the login page.
 */
export async function handoff(ticket: string) {
  return apiFetch<HandoffResponse>("/api/auth/handoff/", {
    method: "POST",
    body: { ticket },
    auth: false,
    scope: "tenant",
  });
}

/** Step 1: emails a confirmation link. No account exists until step 2. */
export type ParentSignupPayload = {
  email: string;
  first_name: string;
  last_name: string;
  /** Linking codes from an invite link; redeemed once the email is confirmed. */
  codes?: string[];
};

export async function parentSignup(payload: ParentSignupPayload) {
  return apiFetch<{ detail: string; confirm_url?: string }>(
    "/api/memberships/parents/signup/",
    {
      method: "POST",
      body: payload,
      auth: false,
      scope: "tenant",
    },
  );
}

/**
 * Step 2: token from the emailed link. ``password`` is required for a new
 * email and ignored when the email already has a Kowe account.
 */
export type ConfirmParentSignupPayload = {
  token: string;
  password?: string;
};

export type ConfirmParentSignupResponse = {
  detail: string;
  created_user: boolean;
  /** Children linked from the codes in the invite link. */
  linked: { student_id: string; name: string }[];
  not_linked: { code: string; reason: string }[];
  /**
   * A session when this signup created the account. Null when the email
   * already had one: that person signs in with their own password.
   */
  session: LoginResponse | null;
};

export async function confirmParentSignup(payload: ConfirmParentSignupPayload) {
  return apiFetch<ConfirmParentSignupResponse>("/api/memberships/parents/signup/confirm/", {
    method: "POST",
    body: payload,
    auth: false,
    scope: "tenant",
  });
}

/** Persist successful school session after login / 2FA. */
export function applyAuthSuccess(data: LoginResponse): SchoolRole | null {
  if (!isSchoolRole(data.role)) {
    clearSchoolSession();
    return null;
  }
  if (data.csrfToken) setCsrfToken(data.csrfToken);
  if (data.access) setAccessToken(data.access);
  setRole(data.role);
  setPreAuthToken(null);
  return data.role;
}

export function applyPreAuthChallenge(data: LoginResponse): void {
  if (data.csrfToken) setCsrfToken(data.csrfToken);
  if (data.pre_auth_token) setPreAuthToken(data.pre_auth_token);
  if (isSchoolRole(data.role)) setRole(data.role);
  setAccessToken(null);
}

/**
 * Start the session a signup returned (same shape as login).
 *
 * Stores the tokens and returns where to go next: the role's home, or the
 * 2FA setup/verify step for admin and bursar. Null when there is no
 * session, so the caller sends the person to sign in instead.
 */
export function startSignupSession(
  session: LoginResponse | null | undefined,
  setSession: (access: string, role: SchoolRole, profile?: MeResponse | null) => void,
): string | null {
  if (!session) return null;
  if (session.requires_2fa && session.pre_auth_token) {
    applyPreAuthChallenge(session);
    return session.enrollment_required ? "/2fa/setup" : "/2fa/verify";
  }
  if (session.access && isSchoolRole(session.role)) {
    applyAuthSuccess(session);
    setSession(session.access, session.role, session.me);
    return ROLE_HOME[session.role];
  }
  return null;
}
