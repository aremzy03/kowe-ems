// Shared by the k6 scripts. Run qa/perf/tokens.py first.
import http from 'k6/http';
import { check } from 'k6';
export const S = JSON.parse(open('../.sessions/perf.json'));
export const P = JSON.parse(open('../.sessions/perf_class.json'));  // the 50-student class from heavy_jobs.py
export const pupils = P.roster[P.arms[0]];
const I = S.ids, sc = `class_level=${P.class_level}&arm=${P.arms[0]}&term=${I.term}`;
export const today = new Date().toISOString().slice(0, 10);
export function params(role, name, extra = {}) {
  return { headers: { Authorization: `Bearer ${S.users[role]}`, 'X-Tenant-Slug': 'qa2', Origin: 'https://qa2.kowe-staging.app',
    'User-Agent': 'kowe-qa-claude/1.0', ...extra }, tags: { name }, timeout: '70s' };
}
export function get(role, name, path) {
  const r = http.get(S.api + path, params(role, name));
  check(r, { 'status 200': (x) => x.status === 200 });
  return r;
}
// name: [role, path]
export const READS = {
  'me': ['admin', '/api/auth/me/'],
  'admin todos': ['admin', '/api/academics/todos/'],
  'students page': ['admin', '/api/academics/students/?page_size=50'],
  'students search': ['admin', '/api/academics/students/?search=ada%20okafor'],
  'enrollments page': ['admin', `/api/academics/enrollments/?term=${I.term}&page_size=50`],
  'attendance overview': ['admin', `/api/attendance/admin/overview/?date=${today}`],
  'results status': ['admin', `/api/assessment/results/class/?${sc}`],
  'broadsheet': ['admin', `/api/assessment/broadsheet/?${sc}`],
  'invoices page': ['bursar', `/api/finance/invoices/?term=${I.term}&page_size=50`],
  'payments page': ['bursar', '/api/finance/payments/?page_size=50'],
  'defaulters': ['bursar', `/api/finance/defaulters/?term=${I.term}`],
  'collections': ['bursar', `/api/finance/dashboard/collections/?term=${I.term}`],
  'arrears': ['bursar', `/api/finance/dashboard/arrears/?term=${I.term}`],
  'class register': ['admin', `/api/attendance/register/?${sc}&date=${today}`],
  'teacher progress': ['teacher', `/api/assessment/my-progress/?term=${I.term}`],
  'parent invoices': ['parent', '/api/finance/my-invoices/'],
  'parent results': ['parent', `/api/assessment/results/student/?student=${I.students[0]}&term=${I.term}`],
  'parent report card': ['parent', `/api/assessment/report-cards/?student=${I.students[0]}&term=${I.term}`],
};
export function table(data, file) {
  const rows = Object.entries(data.metrics).filter(([k]) => k.startsWith('http_req_duration{name:')).map(([k, m]) => {
    const n = k.slice(23, -1), f = data.metrics[`http_req_failed{name:${n}}`];
    return { name: n, n: f ? f.values.passes + f.values.fails : 0, p50: m.values.med, p95: m.values['p(95)'], max: m.values.max, failed: f ? f.values.passes : 0 };
  }).filter((r) => r.n).sort((a, b) => b.p50 - a.p50);
  const ms = (x) => String(Math.round(x)).padStart(7);
  return { stdout: 'endpoint                  n     p50     p95     max  failed\n' + rows.map((r) => r.name.padEnd(22) + String(r.n).padStart(5) + ms(r.p50) + ms(r.p95) + ms(r.max) + String(r.failed).padStart(8)).join('\n') + '\n',
    [file]: JSON.stringify(rows, null, 1) };
}
export function perName(names) { const t = {}; for (const n of names) { t[`http_req_duration{name:${n}}`] = ['max>=0']; t[`http_req_failed{name:${n}}`] = ['rate>=0']; } return t; }
