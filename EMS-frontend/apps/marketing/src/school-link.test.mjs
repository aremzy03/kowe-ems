// Run with `npm test --workspace=@ems/marketing` (Node 22.18+ reads the .ts file directly).
import assert from "node:assert/strict";
import { test } from "node:test";
import { schoolLinkTarget } from "./school-link.ts";

const ID = "0b0f6a52-6f0e-4c39-9a55-3d1c2f7e8a10";
const go = (rest) => schoolLinkTarget(`/go/${rest}`, "kowe.app");

test("opens each page the API links to", () => {
  assert.equal(go("testacademy.fees"), "https://testacademy.kowe.app/parent/fees");
  assert.equal(go("st-marys.results"), "https://st-marys.kowe.app/parent/results");
  assert.equal(go("testacademy.notices"), "https://testacademy.kowe.app/parent/announcements");
  assert.equal(go(`testacademy.pay.${ID}`), `https://testacademy.kowe.app/parent/fees/pay?invoice=${ID}`);
  assert.equal(go("TestAcademy.fees/"), "https://testacademy.kowe.app/parent/fees");
});

test("uses the configured domain", () => {
  assert.equal(
    schoolLinkTarget("/go/testacademy.fees", "kowe-staging.app"),
    "https://testacademy.kowe-staging.app/parent/fees",
  );
  assert.equal(schoolLinkTarget("/go/testacademy.fees", ""), null);
});

test("refuses anything else", () => {
  for (const bad of [
    "", "testacademy", ".fees", "testacademy.", "testacademy.admin", "testacademy.constructor",
    "testacademy.__proto__", "testacademy.fees.extra", "testacademy.pay", "testacademy.pay.123",
    `testacademy.pay.${ID}.x`, `testacademy.pay.${ID}&next=x`, "evil.com", "evil.com.fees",
    "evil%2ecom%2f.fees", "a@evil.fees", "-bad.fees", "bad-.fees", "testacademy.fees/../x",
  ]) {
    assert.equal(go(bad), null, bad);
  }
});
