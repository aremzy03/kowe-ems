import type { NextConfig } from "next";
import path from "path";

const repoRoot = path.join(__dirname, "../..");

/*
 * kowe.app must never ship a waitlist with nowhere to sign up. Cloudflare
 * Workers Builds sets WORKERS_CI_BRANCH; on the production branch the build
 * stops (and the live site stays as it was) unless the Tally embed URL is set.
 * Preview branches, CI and local builds still build, and show a placeholder.
 */
const PRODUCTION_BRANCH = "main";
if (process.env.WORKERS_CI_BRANCH === PRODUCTION_BRANCH) {
  const tally = process.env.NEXT_PUBLIC_TALLY_FORM_URL?.trim() ?? "";
  if (!/^https:\/\/tally\.so\//.test(tally)) {
    throw new Error(
      `NEXT_PUBLIC_TALLY_FORM_URL must be a https://tally.so/ embed link for a production build of kowe.app (got "${tally}"). ` +
        "Set it in Cloudflare: Workers & Pages > kowe-marketing > Settings > Build > Variables and secrets.",
    );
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
