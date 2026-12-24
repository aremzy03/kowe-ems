import { schoolLinkTarget } from "./school-link";

/**
 * Worker in front of the static marketing site (kowe.app). Only /ingest/* and
 * /go/* reach it (wrangler.jsonc "run_worker_first"); every other request goes
 * straight to the static files in out/.
 *
 * /go/* sends WhatsApp message buttons on to the school's portal
 * (school-link.ts). A link we don't recognise goes to the home page.
 *
 * /ingest/* is the same-origin PostHog proxy the Next apps get from
 * next.config.ts rewrites, which a static export can't have. Ad blockers drop requests to posthog.com but not to kowe.app/ingest.
 * See EMS-api/EMS-PostHog-Playbook.md, Prompt 7.
 */

interface Env {
  ASSETS: { fetch(request: Request): Promise<Response> };
  /** Parent domain of the schools, e.g. kowe.app (wrangler.jsonc "vars"). */
  SCHOOL_DOMAIN: string;
}

const API_HOST = "eu.i.posthog.com";
const ASSET_HOST = "eu-assets.i.posthog.com";

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/go/")) {
      const target = schoolLinkTarget(url.pathname, env.SCHOOL_DOMAIN);
      return new Response(null, {
        status: 302,
        headers: { location: target ?? new URL("/", url).toString(), "cache-control": "no-store" },
      });
    }
    if (!url.pathname.startsWith("/ingest/") && url.pathname !== "/ingest") {
      return env.ASSETS.fetch(request);
    }

    const path = url.pathname.replace(/^\/ingest/, "") || "/";
    const host = path.startsWith("/static/") || path.startsWith("/array/") ? ASSET_HOST : API_HOST;
    const target = new URL(path + url.search, `https://${host}`);

    const headers = new Headers(request.headers);
    // kowe.app has no cookies PostHog needs; don't forward any.
    headers.delete("cookie");
    headers.set("host", host);
    const ip = request.headers.get("cf-connecting-ip");
    if (ip) headers.set("x-forwarded-for", ip);

    const hasBody = request.method !== "GET" && request.method !== "HEAD";
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      redirect: "manual",
    });

    // Never let PostHog set cookies on kowe.app.
    const response = new Response(upstream.body, upstream);
    response.headers.delete("set-cookie");
    return response;
  },
};
