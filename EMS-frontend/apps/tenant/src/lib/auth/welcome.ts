/**
 * A school owner fresh from kowe.app/start (self-serve signup). The welcome
 * page remembers the school's name for this tab so 2FA setup can greet them
 * by it; setup forgets it once 2FA is on.
 */
const KEY = "kowe.welcome.school";

export function rememberWelcome(schoolName: string | undefined): void {
  try {
    sessionStorage.setItem(KEY, schoolName?.trim() || "Your school");
  } catch {
    /* storage blocked: the greeting is a nicety */
  }
}

export function welcomeSchool(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function forgetWelcome(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    /* nothing to forget */
  }
}
