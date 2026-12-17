# Sent log

Every email the bot sends or saves as a draft, one row each, newest first. Rule 1 is checked against this file: before writing any email, look for the person id **and** the email address in the last 7 days. The log starts empty.

`Kind` is `ask` (the first email about an incident) or `fixed` ("Hey, this is fixed."). `Delivered` is `draft` or `sent`.

| Date (UTC) | PostHog person id | Email | Kind | Incident id | Resend thread id | Delivered |
| --- | --- | --- | --- | --- | --- | --- |
