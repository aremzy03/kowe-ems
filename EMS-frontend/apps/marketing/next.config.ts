import type { NextConfig } from "next";
import path from "path";

const repoRoot = path.join(__dirname, "../..");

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
