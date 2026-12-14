import type { NextConfig } from "next";
import { withPostHogConfig } from "@posthog/nextjs-config";
import path from "path";

const repoRoot = path.join(__dirname, "../..");

// Sent with every response. The policy blocks framing (clickjacking), plugins
// and <base>/form hijacking. It does not limit script sources yet: Next.js
// inlines scripts, so that needs per-request nonces.
const securityHeaders = [
  {
    key: "Content-Security-Policy",
    value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'",
  },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  // Short on purpose, like the API's SECURE_HSTS_SECONDS: browsers can't be
  // told to forget it. Raise both to 31536000 once the domain is settled.
  { key: "Strict-Transport-Security", value: "max-age=300" },
];

const nextConfig: NextConfig = {
  // Docker builds set NEXT_OUTPUT=standalone: a self-contained server.js
  // with only the traced node_modules. Local `next start` keeps the default.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  // npm workspaces hoist next to the monorepo root
  outputFileTracingRoot: repoRoot,
  turbopack: {
    root: repoRoot,
  },
  // next/image is not used: leave its public resize endpoint off.
  images: { unoptimized: true },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
  // PostHog through this app's own host (playbook D7): ad blockers drop
  // calls to posthog.com. EU cloud.
  async rewrites() {
    return [
      {
        source: "/ingest/static/:path*",
        destination: "https://eu-assets.i.posthog.com/static/:path*",
      },
      {
        source: "/ingest/array/:path*",
        destination: "https://eu-assets.i.posthog.com/array/:path*",
      },
      {
        source: "/ingest/:path*",
        destination: "https://eu.i.posthog.com/:path*",
      },
    ];
  },
  // PostHog API paths end in a slash; don't redirect them.
  skipTrailingSlashRedirect: true,
};

// Source maps to PostHog error tracking (playbook Prompt 6). Only when the
// build has both values: local builds and CI without secrets build as before.
// The key reaches Docker builds as a BuildKit secret, never a build arg.
// deleteAfterUpload: the .map files are removed, so the server never serves them.
const posthogApiKey = process.env.POSTHOG_PERSONAL_API_KEY;
const posthogProjectId = process.env.POSTHOG_PROJECT_ID;

export default posthogApiKey && posthogProjectId
  ? withPostHogConfig(nextConfig, {
      personalApiKey: posthogApiKey,
      projectId: posthogProjectId,
      host: "https://eu.posthog.com",
      sourcemaps: {
        enabled: true,
        releaseName: "kowe-platform",
        releaseVersion: process.env.NEXT_PUBLIC_KOWE_RELEASE || undefined,
        deleteAfterUpload: true,
        // A bad key or a PostHog outage warns instead of failing the deploy;
        // the maps are still deleted, so they are never served.
        failOnError: false,
      },
    })
  : nextConfig;
