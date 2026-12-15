# Incidents log

Every incident the bot has looked at, one row each, newest first, so the next run does not handle it again. Incident id: `<person id>:<session id>:<signal>` (see [rules.md](rules.md), Definitions). The log starts empty.

`Status` is one of:

- `emailed`: an `ask` email went out (see [sent.md](sent.md));
- `skipped: <reason>`: not emailed, for example `internal`, `no email`, `staging`, `student`, `emailed in last 7 days`;
- `fixed-notice waiting until YYYY-MM-DD`: owed "Hey, this is fixed." but blocked by rule 1;
- `fixed-notice sent`: that notice has gone out.

| First seen (UTC) | Incident id | Signal | Page / what happened | School | Status |
| --- | --- | --- | --- | --- | --- |
