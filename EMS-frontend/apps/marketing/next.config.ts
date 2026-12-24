import type { NextConfig } from "next";
import path from "path";
import { PRIVACY_READY, TERMS_READY } from "./src/lib/company";

const repoRoot = path.join(__dirname, "../..");

/*
 * kowe.app must never ship a call to action that goes nowhere. Cloudflare
 * Workers Builds sets WORKERS_CI_BRANCH; on the production branch the build
 * stops (and the live site stays as it was) unless:
 *  - sign-up closed (the waitlist site): the Tally embed URL is set;
 *  - sign-up open (NEXT_PUBLIC_SIGNUP_OPEN=true): /start can reach the API
 *    over https, has a Turnstile site key, and its required "I agree"
 *    checkbox links to real Terms and Privacy pages.
 * Preview branches, CI and local builds still build, and show a placeholder.
 */
const PRODUCTION_BRANCH = "main";
if (process.env.WORKERS_CI_BRANCH === PRODUCTION_BRANCH) {
  const where = "Set it in Cloudflare: Workers & Pages > kowe-ems > Settings > Build > Variables and secrets.";
  // Nothing may link to our own Terms or policy while they are drafts (src/lib/company.ts).
  for (const [name, page, ready] of [
    ["NEXT_PUBLIC_PRIVACY_URL", "/privacy", PRIVACY_READY],
    ["NEXT_PUBLIC_TERMS_URL", "/terms", TERMS_READY],
  ] as const) {
    const path = (process.env[name]?.trim() ?? "").replace(/^https:\/\/(www\.)?kowe\.app/, "");
    if (!ready && path.startsWith(page)) {
      throw new Error(`${name} links to ${page}, which is still a draft. Finish src/lib/company.ts first, or unset the variable.`);
    }
  }
  if (process.env.NEXT_PUBLIC_SIGNUP_OPEN?.trim() === "true") {
    const api = process.env.NEXT_PUBLIC_API_URL?.trim() ?? "";
    if (!/^https:\/\//.test(api)) {
      throw new Error(`NEXT_PUBLIC_API_URL must be an https:// URL for a production build of kowe.app with sign-up open (got "${api}"). ${where}`);
    }
    if (!process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY?.trim()) {
      throw new Error(`NEXT_PUBLIC_TURNSTILE_SITE_KEY must be set for a production build of kowe.app with sign-up open. ${where}`);
    }
    // A failed or timed-out build must always offer a person to contact.
    if (!process.env.NEXT_PUBLIC_WHATSAPP_NUMBER?.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(process.env.NEXT_PUBLIC_CONTACT_EMAIL?.trim() ?? "")) {
      throw new Error(`Set NEXT_PUBLIC_CONTACT_EMAIL (or NEXT_PUBLIC_WHATSAPP_NUMBER) for a production build of kowe.app with sign-up open: failed sign-ups show it. ${where}`);
    }
    for (const name of ["NEXT_PUBLIC_TERMS_URL", "NEXT_PUBLIC_PRIVACY_URL"]) {
      const url = process.env[name]?.trim() ?? "";
      if (!/^(https:\/\/|\/[a-z])/.test(url)) {
        throw new Error(`${name} must be a path such as /terms or an https:// link for a production build of kowe.app with sign-up open (got "${url}"). ${where}`);
      }
    }
  } else {
    const tally = process.env.NEXT_PUBLIC_TALLY_FORM_URL?.trim() ?? "";
    if (!/^https:\/\/tally\.so\//.test(tally)) {
      throw new Error(
        `NEXT_PUBLIC_TALLY_FORM_URL must be a https://tally.so/ embed link for a production build of kowe.app (got "${tally}"). ${where}`,
      );
    }
  }
}

// The marketing site is fully static: `next build` writes plain files to
// out/, served at the root of kowe.app. Schools stay on {slug}.kowe.app.
const nextConfig: NextConfig = {
  output: "export",
  images: { unoptimized: true },
  outputFileTracingRoot: repoRoot,
  turbopack: {
    root: repoRoot,
  },
};

export default nextConfig;
