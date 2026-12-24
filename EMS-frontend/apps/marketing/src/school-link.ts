/**
 * kowe.app/go/{slug}.{page}: the button in Kowe's WhatsApp messages. Meta
 * fixes a button's domain when it approves the template, but each school has
 * its own subdomain, so every button comes here and is sent on to the school.
 *
 * The API builds these links (EMS-api/communications/whatsapp_templates.py,
 * PORTAL_PAGE_*). Links in sent messages live on, so don't rename a page.
 */

const PAGES: Record<string, string> = {
  fees: "/parent/fees",
  results: "/parent/results",
  notices: "/parent/announcements",
};

// Same shape as the API's slug rule (platform_admin/services.py, _SLUG_RE).
const SLUG = /^[a-z][a-z0-9-]{1,38}[a-z0-9]$/;
const INVOICE_ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

/**
 * The school page a /go/ path opens, or null if it isn't a link we send.
 * Only known pages on a subdomain of `schoolDomain` come back, so this can't
 * be used to redirect anyone to another site.
 */
export function schoolLinkTarget(pathname: string, schoolDomain: string): string | null {
  const match = /^\/go\/([^/]+)\/?$/.exec(pathname);
  if (!match || !schoolDomain) return null;
  const [slug, page, id, ...rest] = match[1].toLowerCase().split(".");
  if (!SLUG.test(slug) || rest.length > 0) return null;

  const origin = `https://${slug}.${schoolDomain}`;
  if (page === "pay") {
    return id && INVOICE_ID.test(id) ? `${origin}/parent/fees/pay?invoice=${id}` : null;
  }
  if (id !== undefined || !Object.hasOwn(PAGES, page ?? "")) return null;
  return origin + PAGES[page];
}
