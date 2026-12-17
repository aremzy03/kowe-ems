import { clearCsrfToken } from "@/lib/api/csrf";

/**
 * In-memory access token store (+ optional sessionStorage).
 * Never store the refresh token in JS — it is httpOnly on the API host.
 *
 * XSS note: sessionStorage persistence of the access JWT is convenient for
 * reload but readable by any XSS on the school origin. Prefer short-lived
 * access tokens; clear on logout.
 *
 * Platform sessions use separate keys (`apps/platform`).
 */

/**
 * Roles the school app signs in. A platform admin is not one of them: the
 * school app never opens a platform session or sends anyone to the platform app.
 */
export type SchoolRole = "admin" | "teacher" | "bursar" | "parent";

export function isSchoolRole(value: unknown): value is SchoolRole {
  return value === "admin" || value === "teacher" || value === "bursar" || value === "parent";
}

const ACCESS_KEY = "ems_school_access";
const ROLE_KEY = "ems_school_role";
const PRE_AUTH_KEY = "ems_school_pre_auth";

let memoryAccess: string | null = null;
let memoryRole: SchoolRole | null = null;
let memoryPreAuth: string | null = null;

function canUseStorage(): boolean {
  return typeof window !== "undefined" && typeof sessionStorage !== "undefined";
}

export function getAccessToken(): string | null {
  if (memoryAccess) return memoryAccess;
  if (!canUseStorage()) return null;
  return sessionStorage.getItem(ACCESS_KEY);
}

export function setAccessToken(token: string | null): void {
  memoryAccess = token;
  if (token) setSessionHint(true);
  if (!canUseStorage()) return;
  if (token) sessionStorage.setItem(ACCESS_KEY, token);
  else sessionStorage.removeItem(ACCESS_KEY);
}

/*
 * Session hint: a non-secret "this browser has signed in before" flag in
 * localStorage (shared by tabs, unlike the access token). Page loads only
 * try the cookie refresh when it is set, so signed-out visitors do not
 * spend the API's auth rate limit on a refresh that cannot succeed.
 */
const SESSION_HINT_KEY = "ems_school_session_hint";

function setSessionHint(on: boolean): void {
  if (typeof window === "undefined") return;
  try {
    if (on) localStorage.setItem(SESSION_HINT_KEY, "1");
    else localStorage.removeItem(SESSION_HINT_KEY);
  } catch {
    // Storage blocked (private mode): fall back to always trying refresh.
  }
}

export function hasSessionHint(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return localStorage.getItem(SESSION_HINT_KEY) === "1";
  } catch {
    return true;
  }
}

/** Sign-in, sign-up and 2FA pages: the visitor has no session to restore. */
const PUBLIC_AUTH_PATHS = [
  "/login",
  "/forgot-password",
  "/reset-password",
  "/accept-invite",
  "/invite/accept",
  "/parents/signup",
  "/2fa/",
];

export function isPublicAuthPath(pathname: string): boolean {
  return PUBLIC_AUTH_PATHS.some((p) =>
    p.endsWith("/") ? pathname.startsWith(p) : pathname === p || pathname.startsWith(`${p}/`),
  );
}

export function getRole(): SchoolRole | null {
  if (memoryRole) return memoryRole;
  if (!canUseStorage()) return null;
  const raw = sessionStorage.getItem(ROLE_KEY);
  return isSchoolRole(raw) ? raw : null;
}

export function setRole(role: SchoolRole | null): void {
  memoryRole = role;
  if (!canUseStorage()) return;
  if (role) sessionStorage.setItem(ROLE_KEY, role);
  else sessionStorage.removeItem(ROLE_KEY);
}

export function getPreAuthToken(): string | null {
  if (memoryPreAuth) return memoryPreAuth;
  if (!canUseStorage()) return null;
  return sessionStorage.getItem(PRE_AUTH_KEY);
}

export function setPreAuthToken(token: string | null): void {
  memoryPreAuth = token;
  if (!canUseStorage()) return;
  if (token) sessionStorage.setItem(PRE_AUTH_KEY, token);
  else sessionStorage.removeItem(PRE_AUTH_KEY);
}

export function clearSchoolSession(): void {
  setSessionHint(false);
  setAccessToken(null);
  setRole(null);
  setPreAuthToken(null);
  clearCsrfToken();
}

export type AuthTokens = {
  access: string;
  role?: SchoolRole;
};
