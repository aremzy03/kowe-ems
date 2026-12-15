import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

export const QA = resolve(__dirname, "../..");

/** qa/.env.staging, the same file the Python scripts use. */
export const env: Record<string, string> = {
  QA2_URL: "https://qa2.kowe-staging.app",
  ...Object.fromEntries(
    readFileSync(resolve(QA, ".env.staging"), "utf8")
      .split("\n")
      .map((l) => l.trim())
      .filter((l) => /^[A-Z0-9_]+=/.test(l))
      .map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]),
  ),
};

/** RFC 6238, SHA1, 6 digits, 30 s. */
export function totp(secret: string, at = Date.now()): string {
  let bits = "";
  for (const c of secret.toUpperCase().replace(/=+$/, ""))
    bits += "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(c).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 30_000)));
  const h = createHmac("sha1", key).update(counter).digest();
  const o = h[h.length - 1] & 15;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1e6).padStart(6, "0");
}
