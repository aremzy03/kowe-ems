import { PLATFORM_HOST, ROOT_DOMAIN } from "@/lib/api/config";

/** Infrastructure hosts under ROOT_DOMAIN that are never schools. */
const NON_TENANT_LABELS = new Set(["api", "ops", "www"]);

/**
 * Derive school slug from the frontend hostname.
 * `{slug}.{ROOT_DOMAIN}` → slug (lowercase).
 * Returns null for ROOT_DOMAIN itself, PLATFORM_HOST, infrastructure hosts
 * (api., ops., www.) or unparseable hosts.
 *
 * With ROOT_DOMAIN=kowe.app, PLATFORM_HOST=platform.kowe.app:
 *   greenfield.kowe.app       → "greenfield"
 *   GreenField.kowe.app:3000  → "greenfield"
 *   kowe.app                  → null (marketing)
 *   platform.kowe.app         → null
 *   api.kowe.app / ops.kowe.app / www.kowe.app → null
 *   a.b.kowe.app              → null (nested label)
 *   school.example.com        → null (other domain)
 *   127.0.0.1 / 0.0.0.0       → null
 * The API refuses these labels as school slugs (RESERVED_SLUGS), so no
 * school can ever be named after them.
 */
export function getTenantSlug(hostname?: string): string | null {
  const host = (hostname ?? (typeof window !== "undefined" ? window.location.hostname : ""))
    .toLowerCase()
    .split(":")[0]
    .trim();

  if (!host) return null;

  const root = ROOT_DOMAIN.toLowerCase();
  const platform = PLATFORM_HOST.toLowerCase().split(":")[0];

  if (host === root || host === platform) return null;
  if (host === "127.0.0.1" || host === "0.0.0.0") return null;

  const suffix = `.${root}`;
  if (!host.endsWith(suffix)) return null;

  const label = host.slice(0, -suffix.length);
  if (!label || label.includes(".")) return null;
  if (NON_TENANT_LABELS.has(label)) return null;

  return label;
}
