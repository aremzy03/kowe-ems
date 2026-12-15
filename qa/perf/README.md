# Load tests (staging, qa2)

Run from the repo root. Access tokens last 15 minutes, so run `tokens.py` again before each long run.

1. `python3 qa/perf/seed_volume.py` (once: 2,000 students), then `python3 qa/perf/heavy_jobs.py` (timings; its first two arms end up published, so a second run can't rewrite those marks)
2. `python3 qa/perf/tokens.py`
3. `k6 run -e OUT=volume qa/perf/baseline.js`: one user
4. `k6 run -e RATE=20 -e DUR=45s qa/perf/load.js`: results day; `-e MODE=register -e RATE=4`: register rush
5. `python3 qa/perf/fill_marks.py`, then `python3 qa/perf/recompute.py 2` while step 4 runs

Limits: 600 requests/min per user and 30 report cards/min per user. Keep runs short or k6 measures 429s.
