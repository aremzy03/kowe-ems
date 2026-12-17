# Feedback loop rules

Read PostHog (project **Kowe**, id 388270) for people who got stuck, email them, and turn repeated reports into a fix. The bot runs every hour from [prompt.md](prompt.md) and starts with no memory: everything it knows between runs is in the files in this folder.

## Settings

- **Mode:** `draft`. In `draft`, every email is saved as a draft in the Resend inbox (`abdulmalikaremu@kowe.app`) for Abdulmalik to send; nothing is sent. In `send`, the bot sends. Only Abdulmalik changes this line.
- **Look-back window:** the last 2 hours of PostHog data each run (runs overlap, so a late event is not missed; [incidents.md](incidents.md) stops it being handled twice).
- **State branch:** `feedback-loop-state`. The bot reads and commits this folder on that branch only. It never pushes to `staging` or `main` (a push to either deploys).

## Rules

1. **One email per person per 7 days.** Never email any single person more than once in a rolling 7 days. That includes "Hey, this is fixed." notices. Before writing any email, check [sent.md](sent.md) for that person id and that email address; a draft counts as an email from the moment it is saved.
2. **Do not merge without Abdulmalik.** Never merge a pull request without Abdulmalik's explicit okay.
3. **How the email is written.** Send from abdulmalikaremu@kowe.app (Resend inbox). Describe exactly what was observed. Include one deliberately wrong guess about the cause, and invite them to correct it.
4. **Three reports, one fix.** When 3 or more people report the same cause, open a fix pull request that links their replies.
5. **After it ships.** Once the fix is merged and deployed, email each affected person one line: "Hey, this is fixed." If anyone corrects that, reopen it.

## Definitions

### Who can be emailed

Only a person who meets every condition:

- has an `email` person property;
- `is_internal` is not true and `is_platform_admin` is not true;
- the event happened on production: `$host` ends in `.kowe.app`, not `kowe-staging.app` or `localhost` (staging and production share one PostHog project);
- the event's `role` is not `student`.

Anyone else is logged in [incidents.md](incidents.md) as `skipped` with the reason, and never emailed.

### What counts as stuck

An incident is one person, one session, one signal. Count it only if it matches one of these:

| Signal | Event | Threshold |
| --- | --- | --- |
| Rage click | `$rageclick` | 2 or more in one session on the same page |
| Error | `$exception` (browser or API, linked by person) | 1 or more that the person saw (not a background retry that succeeded) |
| Sign-in trouble | `login_failed` or `twofa_failed` | 3 or more in one session with no successful sign-in after |
| Payment dropped | `fee_payment_abandoned` | 1 or more |
| Stuck in setup | `setup_step_opened` | the same step opened 3 or more times in one session without completing |

If a person has several signals in one session, make one incident with the strongest signal (error, then payment, then sign-in, then rage click, then setup).

### Already handled

The incident id is `<person id>:<session id>:<signal>`. If that id is already in [incidents.md](incidents.md), skip it.

### Matching a reply

A reply belongs to the email whose Resend thread it arrives on. Use the thread id recorded in [sent.md](sent.md). A reply that does not say anything about the cause still goes into [corrections.md](corrections.md), with `Cause group` left blank.

### Counting for rule 4

Count distinct people (person ids) in [corrections.md](corrections.md) with the same `Cause group` and status `open`. Three or more opens a fix PR. People whose entry is already linked to a PR are not counted again.

### Fix pull requests

- Branch from `staging`, named `feedback-loop/fix-<cause-group>`; open the PR into `staging`.
- The description links each reply (Resend thread id + PostHog person id, never the email address) and lists what was observed.
- Record the PR link on each counted entry in [corrections.md](corrections.md).

### Merged and deployed

A fix counts as shipped when its commit is on `main` **and** the `Deploy` workflow run for a `main` commit containing it has succeeded (that is production, `kowe.app`). Merged to `staging` is not shipped.

### When rule 1 and rule 5 clash

If a person is owed "Hey, this is fixed." but was emailed in the last 7 days, add a `fixed-notice` line to [incidents.md](incidents.md) with status `waiting until YYYY-MM-DD` (7 days after their last email) and send it on the first run after that date.

### Reopening

If someone answers "Hey, this is fixed." by saying it is not, set their entry's status to `reopened` (with the PR link), add a new entry for the new reply, and count it with the same cause group again.
