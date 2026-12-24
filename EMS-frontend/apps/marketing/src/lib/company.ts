/**
 * Who runs Kowe, for the legal pages. null = not known yet: the page shows a
 * marked placeholder. Fill these in once the CAC registration is done.
 *
 * next.config.ts imports this file, so keep it free of "@/" imports.
 */
export const COMPANY = {
  /** As on the CAC certificate, e.g. "Example Technologies Ltd". */
  legalName: null as string | null,
  /** CAC registration number, e.g. "RC 1234567". */
  registrationNumber: null as string | null,
  /** A public address in Nigeria where people can write to the company. */
  address: null as string | null,
  /** The inbox for privacy questions and requests. Someone must read it. */
  privacyEmail: null as string | null,
  /** The Data Protection Officer's name, or the role and firm if outsourced. */
  dpoName: null as string | null,
};

/** The date the policy takes effect, e.g. "1 February 2027". Set it last. */
export const PRIVACY_EFFECTIVE_DATE: string | null = null;

/**
 * What the policy says that isn't true or settled yet. Delete a line once it
 * is done. While any line, or any null above, is left, the page is a draft.
 */
export const PRIVACY_TODO: string[] = [
  "Set PostHog to delete events after 1 year, or change the period if the plan doesn’t allow it.",
  "Build the automatic deletions in “How long we keep it”. Only unfinished sign-ups are deleted today.",
  "Build a way to delete an account, a school that leaves (its stored files too) and a student who has invoices.",
  "Give school admins a way to delete attendance, remarks and parent contacts.",
  "Confirm the providers’ locations: Contabo, Cloudflare R2, Paystack and Tally.",
  "Sign data processing agreements with the providers, and agree one with each school.",
  "Have a lawyer or licensed DPCO confirm the roles, legal bases, transfers abroad, children’s data and the six years for payment records.",
];

const missing = [...Object.values(COMPANY), PRIVACY_EFFECTIVE_DATE].some((v) => !v);

/** false = draft: marked on the page, hidden from search, and kept off kowe.app. */
export const PRIVACY_READY = !missing && PRIVACY_TODO.length === 0;
