/**
 * Who runs Kowe, for the legal pages. null = not known yet: the page shows a
 * marked placeholder.
 *
 * next.config.ts imports this file, so keep it free of "@/" imports.
 */
export const COMPANY = {
  /** As on the CAC certificate, e.g. "Example Technologies Ltd". */
  legalName: "Hivolt Ideal Solutions Nigeria Limited" as string | null,
  /** CAC registration number, e.g. "RC 1234567". */
  registrationNumber: "RC 1641213" as string | null,
  /** A public address in Nigeria where people can write to the company. */
  address: "Block 1, Flat 10 Barbeach Towers, Off Bishop Oluwole Street, Victoria Island, Lagos" as string | null,
  /** The inbox for privacy questions and requests. Someone must read it. */
  privacyEmail: "privacy@kowe.app" as string | null,
  /** The inbox for everything else: support, billing, notices under the Terms. */
  supportEmail: "support@kowe.app" as string | null,
  /** The Data Protection Officer's name, or the role and firm if outsourced. */
  dpoName: "Abdulmalik Aremu" as string | null,
  dpoEmail: "abdulmalikaremu@kowe.app" as string | null,
};

/** The date the policy takes effect, e.g. "1 February 2027". Set it last. */
export const PRIVACY_EFFECTIVE_DATE: string | null = null;

/**
 * What the policy says that isn't true or settled yet. Delete a line once it
 * is done. While any line, or any null above, is left, the page is a draft.
 */
export const PRIVACY_TODO: string[] = [
  "Set PostHog to delete events after 1 year, or change the period if the plan doesn’t allow it.",
  "Run the nightly deletions on production: a dry run first (EMS-api/DEPLOYMENT.md), and set server logs to 30 days.",
  "When someone deletes their account, delete their PostHog person too. It is a manual step today.",
  "Confirm the providers’ locations: Contabo, Cloudflare R2, Paystack and Tally.",
  "Sign data processing agreements with the providers, and agree one with each school.",
  "Have a lawyer or licensed DPCO confirm that the founder can be the Data Protection Officer, the roles, legal bases, transfers abroad, children’s data and the six years for payment records.",
];

const companyKnown = Object.values(COMPANY).every(Boolean);

/** false = draft: marked on the page, hidden from search, and kept off kowe.app. */
export const PRIVACY_READY = companyKnown && !!PRIVACY_EFFECTIVE_DATE && PRIVACY_TODO.length === 0;

/** The date the Terms take effect. Set it last. */
export const TERMS_EFFECTIVE_DATE: string | null = null;

/** Legal choices the Terms leave open. null = marked placeholder. */
export const TERMS = {
  /** The most Kowe pays for a claim: a naira amount, because Kowe earns nothing from schools yet. */
  liabilityCap: null as string | null,
  /** The state whose courts hear disputes, e.g. "Lagos State". */
  courtState: null as string | null,
};

/** As PRIVACY_TODO, for the Terms. */
export const TERMS_TODO: string[] = [
  "Set PLATFORM_COMMISSION_PCT to 0.00 on staging and production. Schools connected before that keep the old percentage at Paystack until it is changed there.",
  "Make a Paystack test payment at 0% to confirm that Kowe pays nothing and Paystack’s fee comes out of the school’s share.",
  "Show the Terms to parents and staff when they create an account, and record the acceptance of schools we set up ourselves. Only school owners who sign up at kowe.app agree today.",
  "Finish the data processing agreement that schools sign with us.",
  "Publish the Privacy Policy first or together with these Terms.",
  "Have a lawyer check it all, especially the liability, refund and ending sections against the Federal Competition and Consumer Protection Act.",
];

export const TERMS_READY =
  companyKnown &&
  !!TERMS_EFFECTIVE_DATE &&
  Object.values(TERMS).every(Boolean) &&
  TERMS_TODO.length === 0;
