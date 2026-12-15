// One user, one request at a time: k6 run -e OUT=small qa/perf/baseline.js
import http from 'k6/http';
import { READS, S, get, params, perName, table } from './lib.js';
export const options = { vus: 1, iterations: 12, summaryTrendStats: ['med', 'p(95)', 'max'], thresholds: perName([...Object.keys(READS), 'health']) };
export default function () {
  http.get(S.api + '/api/health/', params('admin', 'health'));
  for (const [name, [role, path]] of Object.entries(READS)) get(role, name, path);
}
export const handleSummary = (d) => table(d, `qa/perf/results/baseline-${__ENV.OUT || 'run'}.json`);
