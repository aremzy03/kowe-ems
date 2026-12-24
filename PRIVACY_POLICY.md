# Kowe Privacy Policy

<!-- Copy of kowe.app/privacy (EMS-frontend/apps/marketing/src/app/privacy/page.tsx). Change both together. -->

In force from [Effective date]

Draft. This policy is not in force.

Highlighted brackets are still to be filled in. Before publishing, these must also be done:

- Set PostHog to delete events after 1 year, or change the period if the plan doesn’t allow it.
- Run the nightly deletions on production: a dry run first (EMS-api/DEPLOYMENT.md), and set server logs to 30 days.
- When someone deletes their account, delete their PostHog person too. It is a manual step today.
- Confirm the providers’ locations: Contabo, Cloudflare R2, Paystack and Tally.
- Sign data processing agreements with the providers, and agree one with each school.
- Have a lawyer or licensed DPCO confirm that the founder can be the Data Protection Officer, the roles, legal bases, transfers abroad, children’s data and the six years for payment records.

## In short

Kowe is software that schools use for results, attendance, fees and messages to parents. This policy says what personal data that involves, what we do with it, and what you can ask us to do.

- **Your school is in charge of its records.** We keep and process them for the school, on its instructions.
- **We don't sell personal data or show adverts.**
- **Usage analytics are off unless you allow them.** Kowe works the same either way.
- **Most of the data is stored outside Nigeria,** with the companies listed below.
- **You can ask to see, correct or delete your data,** and complain to the Nigeria Data Protection Commission.

## Who is responsible for your data

Kowe is run by Hivolt Ideal Solutions Nigeria Limited, registered in Nigeria with number RC 1641213, of Block 1, Flat 10 Barbeach Towers, Off Bishop Oluwole Street, Victoria Island, Lagos. “We” and “Kowe” in this policy mean that company.

The Nigeria Data Protection Act 2023 gives different duties to whoever decides how data is used:

- **Your school decides** about student, parent and staff records: results, attendance, fees, contact details and the messages it sends. The school is the data controller, and we are its data processor. For these records, ask your school first.
- **We decide** about login accounts, sign-ups by school owners, the waitlist, security and usage analytics. For these we are the data controller, so ask us.

## What we collect

### Students

Added by the school. Students don't have Kowe accounts.

- Name, date of birth, gender, admission number and admission date
- Class, term, and whether they are active, withdrawn or graduated
- Scores, averages, class position, and remarks by teachers and the school admin
- Daily attendance and any note about it
- Fees, payments, debts, discounts, scholarships and waivers
- Report cards, receipts and transcripts

### Parents and guardians

- Name, phone number, email address and relationship to the student. **The school usually gives us these** before you first use Kowe
- If you create an account: your name, email address and password
- Whether you want messages by email or WhatsApp
- Your payments and transcript requests, and the invites and messages sent to you

### School staff

- Name, email address, role, classes and subjects, usually given by the school
- Password, two-step sign-in setup and last sign-in time
- The principal's name, title and signature, for report cards
- A history of important actions, such as changes to marks, payments and access

### School owners and visitors to kowe.app

- When you create a school: your name, email address, phone number, the school's details, your IP address, and when you accepted our terms
- The school's bank account, to receive fees. We keep only the last four digits of its number
- What you enter in the waitlist form, or write to us by email or WhatsApp

### Collected automatically

- Server logs: IP address, browser, and the address of each page or request, which can include words typed in a search box
- Cookies and browser storage, and usage analytics if you allow them. Both are explained below

### What we don't ask for

Kowe has no fields for religion, ethnicity, health, home address, NIN or BVN, and no student photos. We ask schools not to write health or other sensitive details in remarks and notes unless they need to. Parents enter card details with Paystack, not with us.

## Why we use it, and our legal basis

For school records, the school chooses the legal basis and must be able to explain it. For everything else, the basis is ours. These are the bases in section 25 of the Act.

| What we do | Legal basis |
|---|---|
| Keep student records, work out results, and make report cards and transcripts | Decided by the school |
| Record fees, take online payments and issue receipts | Decided by the school |
| Send school notices, fee reminders and parent invites | Decided by the school |
| Create and run your account | Contract: we can’t give you an account without it |
| Create a school when an owner signs up | Contract |
| Keep accounts secure, block abuse, and keep a history of important actions | Legitimate interest: keeping schools’ records safe |
| Answer your questions | Legitimate interest: helping people who contact us |
| Contact you about the waitlist you joined | Consent |
| Usage analytics | Consent |
| Keep records the law requires, such as payment records | Legal obligation |

**No automated decisions.** Kowe calculates averages and class positions from the marks teachers enter. It makes no decision about a student or anyone else on its own.

## Children

Most students in Kowe are children. Their records come from the school, for their education. In Kowe, the school's staff and the parents linked to a student can open them, plus the few others listed under [Who receives it](#share). A parent links to a child with a code from the school.

Accounts are for adults: staff, parents and guardians. We never use children's records for advertising or analytics. A parent or guardian can use the rights below on a child's behalf.

**Draft note:** the lawyer should confirm whether schools must collect parents' consent at enrolment (GAID Art. 18(1)(d), section 31 of the Act).

## Usage analytics, only if you allow them

We ask before turning analytics on. They help us find what is slow or confusing and fix it. If you allow them, our analytics provider, PostHog, receives:

- The pages you open, what you click and the errors you meet
- Your browser, device and approximate location, worked out from your IP address. PostHog is set not to keep the IP address
- **When you're signed in:** your account ID, first name, email address, role and school
- **When you're signed in:** a replay of how you moved through Kowe. Text, pictures and anything you type are hidden, and pages such as marks, results and transcripts are left out

On kowe.app itself there is no replay, and we don't send your name or email address. Replays are deleted after 30 days.

**To change your mind,** open Account or Profile in Kowe and use “Help improve Kowe”, or choose “Analytics choices” at the bottom of kowe.app. It takes effect straight away.

Whatever you choose, our servers count events such as “results published” and report their own errors. If you haven't allowed analytics, these don't include who you are.

## Cookies and browser storage

These are needed for Kowe to work, so we don't ask first:

| What | Why | How long |
|---|---|---|
| Sign-in cookie | Keeps you signed in | 7 days, or until you sign out |
| Security cookie | Stops other sites acting as you | Up to 1 year |
| Sign-in details for the open tab | Your session and role | Until you close the tab |
| Your preferences | Light or dark theme, the child you last viewed, your last school, prompts you closed | Until you clear your browser |
| Unfinished sign-up form | So a refresh doesn’t lose your answers | Until you close the tab |
| Your analytics choice | So we don’t ask on every visit to kowe.app | Until you clear your browser |

If you allow analytics, PostHog also stores an ID in your browser. We remove it when you turn analytics off or sign out. The sign-up page uses Cloudflare Turnstile to check that you're not a bot, and the waitlist form comes from Tally. Both may use their own cookies or storage.

## Who receives it

We share data only with the companies that help us run Kowe, and only what each one needs:

| Company | What it receives, and why | Where |
|---|---|---|
| Contabo | Hosts our servers and database, so it stores everything in Kowe | European Union |
| Cloudflare | Carries and protects all traffic to Kowe. Stores documents, school logos, signatures and backups. Checks for bots at sign-up | Worldwide network; stored files in Europe |
| Paystack | Takes online payments: the payer’s email address, the amount and references. Also the school’s name and bank account number. We don’t send the child’s name | Nigeria and abroad |
| Meta (WhatsApp) | Delivers WhatsApp messages: the parent’s name and phone number, and the message, which can include the child’s name, class, linking code, school and amounts. Never scores | United States and worldwide |
| Resend | Delivers email: names, email addresses, and the message with any receipt attached | European Union |
| PostHog | Usage analytics, if you allow them, and error reports | European Union |
| Slack | Alerts our team when something breaks. An alert can include technical error details | United States and worldwide |
| Tally | Hosts the waitlist form and keeps the answers | European Union |

**Draft note:** confirm the locations for Contabo, Cloudflare R2, Paystack and Tally with each provider.

Other people can see some data too:

- **Your school's staff,** according to their role, and **parents**, for the children linked to them.
- **Anyone with a transcript's code** can check that it is real. They see the student's name, admission number, school, sessions covered and dates, never scores.
- **Our own team,** when needed to run Kowe, fix a problem or help a school.
- **Authorities or a court,** when the law requires it.

## Data stored outside Nigeria

Most of the companies above store or handle data outside Nigeria, mainly in the European Union and the United States. Data protection law there is different from Nigeria's.

The Act allows this where the company receiving the data must protect it to an adequate standard, for example under a contract, or where another condition in section 43 applies, such as the transfer being needed for a service you asked for. You can ask us which protection covers a transfer.

**Draft note:** the lawyer must confirm the basis for each transfer. The data processing agreements it relies on aren't signed yet.

## How long we keep it

| Data | How long | Why |
|---|---|---|
| Results, report cards, transcripts and the student details on them | While the school uses Kowe | Former students ask for transcripts years later |
| Attendance, remarks and parent contacts | The school decides, while it uses Kowe | These are the school’s records |
| Invoices, payments and receipts, with the student’s name and admission number | 6 years after the last payment or change, while the school uses Kowe | Accounting and tax |
| A school that leaves Kowe | Everything deleted within 90 days. We keep only a list of its online payments: reference, amount and date, with no names of people | Time for the school to export its records, and our own accounts |
| Staff, access and activity history | 2 years. If your school deletes you from its staff, your name stays in it until then | Looking into misuse |
| Staff accounts | Until the school deletes them | The school manages its staff |
| Parent accounts not linked to any school | 6 months | In case you return or join another school |
| Message and invite history | 1 year | Checking whether a message arrived |
| Raw payment notices from Paystack | 90 days | Fixing payment problems |
| Server logs | 30 days | Security and fixing faults |
| Completed school sign-ups | While the school uses Kowe | A record of who created the school |
| Unfinished school sign-ups | About 24 hours | So you can finish |
| Analytics replays | 30 days | Finding and fixing problems |
| Analytics events | 1 year | Seeing what changes over time |
| Waitlist answers | 6 months after Kowe opens | Telling you when Kowe opens |
| Backups | Up to 35 days | Recovering from a fault. Deleted data can stay in a backup for this long |

**Draft note:** these deletions are built but not running on the live servers yet. Waitlist answers are deleted by hand.

## How we protect it

- Each school's records are kept in their own separate part of the database.
- Connections to Kowe are encrypted.
- We never store your password itself, only a scrambled form that can't be read back.
- School admins, bursars and our own operators must use two-step sign-in.
- Staff see only what their role allows, and important changes are recorded.
- Repeated wrong passwords lock an account for a while.
- Report cards, receipts and transcripts are private files, opened only after a permission check.

No system is perfectly safe. If a breach is likely to put people at risk, we tell the Nigeria Data Protection Commission within 72 hours of learning of it, and tell you straight away if the risk to you is high. If it involves a school's records, we tell the school so it can do the same.

## Your rights

Under the Act you can ask to:

- **See your data** and get a copy in a common electronic format
- **Correct it** if it is wrong, incomplete or out of date
- **Delete it** when there is no longer a lawful reason to keep it
- **Limit its use** while a request or dispute is being settled
- **Object** to a use based on legitimate interest
- **Withdraw consent** at any time. It doesn't affect what happened before
- **Move your data** to another service
- **Question an automated decision.** Kowe makes none today

**For school records,** such as a mark, an attendance entry or a phone number the school holds, ask the school. If you ask us, we'll pass it on and help the school answer.

**To delete a parent account,** open Account in Kowe and use “Delete my account”. The school keeps its own records.

**To delete a staff account,** ask an admin at your school. If the school doesn't answer, write to us and we'll follow it up with them.

**For anything else about your account, a sign-up or analytics,** write to [privacy@kowe.app](mailto:privacy@kowe.app). We reply within 30 days, usually free of charge. We may ask you to prove who you are, so we don't give your data to someone else.

Sometimes we or the school must keep something, such as a payment record. If so, we'll tell you why.

## Complaints

Please tell us first at [privacy@kowe.app](mailto:privacy@kowe.app), so we can try to put it right. You don't have to: you can complain to the Nigeria Data Protection Commission at any time, at [ndpc.gov.ng/contact](https://ndpc.gov.ng/contact/) or [info@ndpc.gov.ng](mailto:info@ndpc.gov.ng).

## Changes to this policy

When we change this policy we'll update the date at the top. If a change affects how we use your data in an important way, we'll tell account holders by email or in Kowe before it starts, and ask again where we need your consent.

## Contact us

- **Data Protection Officer:** Abdulmalik Aremu, [abdulmalikaremu@kowe.app](mailto:abdulmalikaremu@kowe.app)
- **Email:** [privacy@kowe.app](mailto:privacy@kowe.app)
- **Post:** Hivolt Ideal Solutions Nigeria Limited, Block 1, Flat 10 Barbeach Towers, Off Bishop Oluwole Street, Victoria Island, Lagos

[Back to kowe.app](https://kowe.app)
