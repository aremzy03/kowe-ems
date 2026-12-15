// Dev-only fix for Next.js 15.5 with Turbopack: the dev server throws
// `unrecognized HMR message "{"event":"ping"}"` (logged as unhandledRejection)
// whenever a browser client sends a bare ping on the HMR socket. Next 16
// ignores ping (`case 'ping': break;` in hot-reloader-turbopack.js); 15.5.29,
// the last 15.x, does not. This applies the same one-line fix to the installed
// copy. It is idempotent, runs before `npm run dev`, and does nothing once a
// Next version that already handles ping is installed. Delete this script
// and the tenant `predev` entry after upgrading to Next 16.

import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

const require = createRequire(import.meta.url);
const TAG = "[patch-next-hmr-ping]";

let file;
try {
  const nextDir = dirname(require.resolve("next/package.json", { paths: [process.cwd()] }));
  file = join(nextDir, "dist/server/dev/hot-reloader-turbopack.js");
} catch {
  console.warn(`${TAG} next is not installed; skipping.`);
  process.exit(0);
}

let source;
try {
  source = readFileSync(file, "utf8");
} catch {
  console.warn(`${TAG} ${file} not found; skipping.`);
  process.exit(0);
}

if (/case 'ping':/.test(source)) process.exit(0); // patched, or fixed upstream

const anchor = "case 'client-added-page':\n";
const at = source.indexOf(anchor);
if (at === -1) {
  console.warn(`${TAG} this Next.js version looks different; not patched.`);
  process.exit(0);
}

const indent = source.slice(source.lastIndexOf("\n", at) + 1, at);
const patched =
  source.slice(0, at) +
  `case 'ping': // ${TAG} ignored, as in Next 16\n${indent}` +
  source.slice(at);
writeFileSync(file, patched);
console.log(`${TAG} Next.js dev server now ignores HMR ping messages.`);
