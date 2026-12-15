// Requests arrive at a fixed rate whether or not the API keeps up.
//   MODE=results  parents opening results (reads + a few report cards), RATE requests/s
//   MODE=register 40 classes taking attendance over 2 minutes, plus office browsing
import exec from 'k6/execution';
import http from 'k6/http';
import { check } from 'k6';
import { P, READS, S, get, params, perName, pupils, table, today } from './lib.js';
const rate = +(__ENV.RATE || 5), dur = __ENV.DUR || '60s', mode = __ENV.MODE || 'results';
const I = S.ids, users = Object.keys(S.users), allArms = Object.keys(P.roster);
const arrive = (r, d, fn) => ({ executor: 'constant-arrival-rate', rate: r, timeUnit: '1s', duration: d, preAllocatedVUs: 60, maxVUs: 200, exec: fn });
export const options = {
  scenarios: mode === 'register'
    ? { register: { executor: 'constant-arrival-rate', rate: 1, timeUnit: '3s', duration: '120s', preAllocatedVUs: 20, maxVUs: 60, exec: 'register' }, office: arrive(rate, '120s', 'office') }
    : { parents: arrive(rate, dur, 'parents') },
  summaryTrendStats: ['med', 'p(95)', 'max'],
  thresholds: perName([...Object.keys(READS), 'results (any pupil)', 'report card (any pupil)', 'save register', 'me']),
};
export function parents() {
  const i = exec.scenario.iterationInTest, pupil = pupils[i % pupils.length];
  if (i % Math.max(12, rate * 2) === 0) return get('admin', 'report card (any pupil)', `/api/assessment/report-cards/?student=${pupil}&term=${I.term}`);
  const k = i % 4;
  if (k === 0) return get('admin', 'results (any pupil)', `/api/assessment/results/student/?student=${pupil}&term=${I.term}`);
  if (k === 1) return get(i % 8 < 4 ? 'parent' : 'parent2', 'parent invoices', '/api/finance/my-invoices/');
  if (k === 2) return get(users[i % users.length], 'me', '/api/auth/me/');
  return get('parent', 'parent results', READS['parent results'][1]);
}
export function office() {
  const names = ['students page', 'invoices page', 'payments page', 'attendance overview', 'collections', 'enrollments page', 'teacher progress', 'me'];
  const n = names[exec.scenario.iterationInTest % names.length]; get(READS[n][0], n, READS[n][1]);
}
export function register() {
  const arm = allArms[exec.scenario.iterationInTest % allArms.length], absent = exec.scenario.iterationInTest;
  get('admin', 'class register', `/api/attendance/register/?class_level=${P.class_level}&arm=${arm}&term=${I.term}&date=${today}`);
  const r = http.post(S.api + '/api/attendance/daily/bulk-upsert/', JSON.stringify({ class_level_id: P.class_level, arm_id: arm, term_id: I.term, date: today,
    entries: P.roster[arm].map((s, j) => ({ student_id: s, status: (j + absent) % 2 ? 'present' : 'absent' })) }), params('admin', 'save register', { 'Content-Type': 'application/json' }));
  check(r, { 'status 200': (x) => x.status === 200 });
}
export const handleSummary = (d) => { const o = table(d, `qa/perf/results/${__ENV.OUT || mode}.json`);
  o.stdout += `sent ${d.metrics.http_reqs.values.count}, completed/s ${d.metrics.http_reqs.values.rate.toFixed(1)}, never sent ${d.metrics.dropped_iterations ? d.metrics.dropped_iterations.values.count : 0}\n`; return o; };
