/**
 * Liveness for the Docker HEALTHCHECK, Dokploy and UptimeRobot.
 * No tenant, auth or API call: it only proves the Next.js server answers.
 */
export const dynamic = "force-dynamic";

export function GET() {
  return Response.json(
    { status: "ok" },
    { headers: { "Cache-Control": "no-store" } },
  );
}
