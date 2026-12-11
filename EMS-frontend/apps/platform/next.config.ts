import type { NextConfig } from "next";
import { withPostHogConfig } from "@posthog/nextjs-config";
import path from "path";

const repoRoot = path.join(__dirname, "../..");

const nextConfig: NextConfig = {
  // Docker builds set NEXT_OUTPUT=standalone: a self-contained server.js
  // with only the traced node_modules. Local `next start` keeps the default.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  // npm workspaces hoist next to the monorepo root
  outputFileTracingRoot: repoRoot,
  turbopack: {
    root: repoRoot,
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
