# Kowe E2E (Playwright, against staging)

```bash
cd qa/e2e
npm ci && npx playwright install chromium-headless-shell
npx playwright test            # everything, about 15 minutes
npx playwright test 04-fees    # one file
npx playwright show-report
LOCAL_APP=http://127.0.0.1:3100 npx playwright test 04-fees   # a local school-app build on staging data
```

- Runs on `qa2` only. Needs `qa/.env.staging`, and `qa/.sessions/qa2_ids.json` from `qa/seed/seed_qa2.py`.
- One worker on purpose: the API allows 5 logins and 30 token refreshes a minute per IP, and refresh tokens are single use. Sessions are kept in `qa/.sessions/`.
- `07-platform` is read-only and reuses a saved session. If it is skipped or lands on the login page, delete `qa/.sessions/e2e_platform.json` and run `python3 qa/lib/kowe.py login platform <code>`.
- Each run leaves behind, on qa2: a reversed ₦2,500 payment, a revoked transcript, an announcement, today's register and a new Mathematics mark for Ada. Balances and parent links end where they started.
