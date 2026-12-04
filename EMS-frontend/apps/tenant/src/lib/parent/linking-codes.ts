/**
 * Linking codes carried in a parent invite link (`?codes=A,B`).
 * Signup puts them in the confirmation token; sign-in keeps them in
 * sessionStorage until the parent home links them (see PendingCodes).
 */

export const MAX_CODES = 10;
const PENDING_KEY = "kowe.pendingCodes";

/** "abcd-efgh" → "ABCDEFGH"; null when it is not 8 letters/digits. */
export function normalizeCode(raw: string): string | null {
  const code = raw.replace(/[\s-]/g, "").toUpperCase();
  return /^[A-Z0-9]{8}$/.test(code) ? code : null;
}

/** Valid, de-duplicated codes from a comma list, at most MAX_CODES. */
export function parseCodes(raw: string | null | undefined): string[] {
  const out: string[] = [];
  for (const part of (raw ?? "").split(",")) {
    const code = normalizeCode(part);
    if (code && !out.includes(code)) out.push(code);
  }
  return out.slice(0, MAX_CODES);
}

/** "ABCDEFGH" → "ABCD-EFGH", as printed on the slips. */
export function formatCode(code: string): string {
  return code.length === 8 ? `${code.slice(0, 4)}-${code.slice(4)}` : code;
}

export function savePendingCodes(codes: string[]) {
  if (typeof window === "undefined" || codes.length === 0) return;
  const merged = parseCodes([...readPendingCodes(), ...codes].join(","));
  window.sessionStorage.setItem(PENDING_KEY, merged.join(","));
}

export function readPendingCodes(): string[] {
  if (typeof window === "undefined") return [];
  return parseCodes(window.sessionStorage.getItem(PENDING_KEY));
}

export function clearPendingCodes() {
  if (typeof window !== "undefined") window.sessionStorage.removeItem(PENDING_KEY);
}
