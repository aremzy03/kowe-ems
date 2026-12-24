# Kowe — Legal & Compliance Checklist

What Kowe needs to operate legally in Nigeria, and what to expect in other African countries.

> **Not legal advice.** Drafted 2026-12-21 as a map to take to a Nigerian tech lawyer, an accountant and a DPCO. Nigeria's tax laws were rewritten in 2025 (in force from 2026) and the NDPC's GAID directive was updated in 2025, so confirm every figure and threshold before acting on it.

## Why the list is short

- **Kowe is not a school.** Education regulators (Ministry of Education, NERDC) don't license it.
- **Kowe never holds money.** Fees go payer → Paystack → the school's subaccount, and Kowe only takes a split. That keeps Kowe clear of CBN payment licences.
- **The big obligation is data protection.** Kowe processes children's data (grades, attendance, guardian contacts) for many schools.

---

## 0. Ownership

Kowe is a personal project, self-funded and hosted outside Incel Group's infrastructure. The offer letter was reviewed on 2026-12-21:

- **IP clause:** covers work developed "in the course of your employment". That is narrow and matches the Copyright Act 2022 default. A school system built for yourself isn't an IT Executive's job duty.
- **Outside-business clause:** forbids other business that *conflicts* with your duties unless you have prior written approval. Kowe doesn't conflict unless Incel works in education software.
- **Weak spot:** all of Kowe's git history is from after the employment start date, and much of it was committed during weekday office hours (8am–5pm). Office-hours work is the easiest way for an employer to argue "in the course of employment".

Remaining steps:
- [ ] Read the company **Code of Ethics** (the letter makes it part of the terms). Look for stricter clauses on outside activities, IP or use of company time.
- [ ] Get a **written acknowledgement from Incel** that Kowe is an independent personal project and Incel claims no rights in it (this is the "prior written approval" in the outside-business clause). Have a lawyer read the wording first.
- [ ] From now on, do Kowe work only outside office hours, and never on Incel devices, networks or accounts.
- [ ] Keep a paper trail: receipts for Contabo, domains and Cloudflare, and no Incel email used for Kowe.

## 1. Company (Nigeria)

- [ ] Register a **private limited company (Ltd)** with the Corporate Affairs Commission (CAC), not a business name. Contracts with schools, Paystack, Meta and banks all ask for the CAC certificate and status report.
- [ ] Open a **corporate bank account**.
- [ ] Move service accounts (domains, Cloudflare, Contabo, GHCR, PostHog, Paystack, Meta) into the company's name, or at least a company email.

## 2. Tax

- [ ] Company **TIN** (issued at CAC registration; administered by the Nigeria Revenue Service, formerly FIRS).
- [ ] **Company income tax**: confirm small-company status. Roughly, turnover up to ₦100m and fixed assets under ₦250m means exempt. **Annual returns are still due.**
- [ ] **VAT**: SaaS subscriptions are a taxable service (tuition is exempt, the software is not). Register, confirm with an accountant whether turnover is under the threshold for charging it, and price with VAT in mind.
- [ ] Once you hire: PAYE with the state revenue service, plus pension (PFA), NSITF and ITF.
- [ ] Get an accountant for bookkeeping and annual filings.

## 3. Data protection (NDPA 2023 / NDPC GAID 2025): the main item

### Registration and roles
- [ ] **Register with the NDPC** as a data controller/processor of major importance. Children's data and the education sector likely put Kowe in a higher tier. Renews every year; the fee depends on the tier.
- [ ] **Appoint a Data Protection Officer** (the founder, or an outside firm, at this stage).
- [ ] **Engage a licensed DPCO** (Data Protection Compliance Organisation). It can do the registration and must file the **annual compliance audit return**.

### Documents
- [ ] **Privacy Policy**: covers parents, staff and the marketing site. This is open item **D12** in the self-serve signup playbook.
- [ ] **Terms of Service**: also **D12**. Cover the subscription, billing, refunds, acceptable use and the payment split. FCCPA requires fair and clear consumer terms.
- [ ] **Data Processing Agreement (DPA)** signed by every school:
  - The school is the **controller** of student, guardian and staff data; Kowe is the **processor**.
  - Kowe is the controller only for its own accounts data (parent self-signup, owner signup, marketing, analytics).
  - The school must collect **parent/guardian consent** for children's data (NDPA s.31), normally at enrolment.
  - List sub-processors (see the table below), the security measures, breach notice, deletion and export on exit.
- [ ] **DPIA** (data protection impact assessment), because Kowe processes children's data at scale.
- [ ] **Breach response plan**: notify the NDPC within **72 hours**, and tell the affected schools.
- [ ] **Records of processing**: what data, why, where it's stored and how long it's kept.
- [ ] **Retention policy**: what happens to a school's data when it leaves (export, then delete within N days).

### Cross-border transfers
The NDPA allows data to leave Nigeria with a documented basis (an adequate destination, or contract clauses). Kowe's current sub-processors:

| Sub-processor | What it holds | Where | Basis to document |
|---|---|---|---|
| Contabo (Cloud VPS, EU region) | Database, app, all tenant data | EU | GDPR jurisdiction (adequacy) + Contabo DPA |
| Cloudflare (DNS/proxy, R2, Access, Workers) | Report cards, receipts, transcripts (R2); traffic | Global / R2 region | Cloudflare DPA + standard contractual clauses |
| PostHog (EU cloud, `eu.i.posthog.com`) | Product analytics, masked session replay | EU | PostHog DPA |
| Paystack | Payer and payment data | Nigeria | Paystack is the controller for payment data; its terms |
| Meta (WhatsApp Cloud API) | Guardian phone numbers, notification text | US / global | Meta business terms + standard contractual clauses |
| Email (SMTP provider: TBD) | Email addresses, notification text | TBD | Provider DPA |

- [ ] Sign or accept each provider's DPA, and keep copies.
- [ ] Confirm the R2 bucket's location or jurisdiction setting.
- [ ] Fill in the SMTP provider once chosen.

### In the product
- [ ] Privacy and Terms links on signup, login and the marketing site (part of D12).
- [ ] Parents agree to the Privacy Policy at self-signup; owners agree to the Terms and the DPA at `kowe.app/start`.
- [ ] A way to honour data-subject requests (access, correction, deletion) through the school.
- [ ] Tenant data export and deletion when a school offboards.
- [ ] PostHog replay stays masked everywhere (already decided).

## 4. Payments

- [ ] **No CBN licence is needed** while money flows straight to school subaccounts.
- [ ] **Line not to cross without a lawyer:** holding funds (wallets, escrow, delayed payouts, Kowe collecting and then paying schools). That makes Kowe a payment facilitator and needs a CBN licence.
- [ ] Paystack business KYC: CAC documents, director BVN and ID, proof of address.

## 5. Brand and messaging

- [ ] **Trademark "Kowe"** at the Trademarks Registry (Ministry of Industry, Trade and Investment), in Class 9 (software) and Class 42 (SaaS). Consider the Ọ Tile logo too.
- [ ] **Meta business verification** with CAC documents (needed for WhatsApp templates such as `kowe_parent_invite_v2`).
- [ ] SMS, if added later: register sender IDs through the provider (NCC rules). Kowe needs no NCC licence of its own.

## 6. Not needed now

- Ministry of Education or NERDC approval: Kowe doesn't run a school.
- **NITDA clearance**: only for selling to government or public schools.
- CBN licence: only if Kowe starts holding funds (see §4).

---

## Other African countries

Start by **selling across borders from the Nigerian company**, and register locally once a market justifies it. Every country wants its **own data-protection registration**, and children's data draws extra scrutiny everywhere. Paystack only works in Nigeria, Ghana, Kenya, South Africa and Côte d'Ivoire, which limits the payment side anyway.

| Country | Data protection | Tax / other |
|---|---|---|
| **Ghana** | Data Protection Act 2012: registering with the Data Protection Commission is **mandatory** | GRA VAT on digital services from foreign suppliers |
| **Kenya** | Data Protection Act 2019: ODPC registration is **mandatory for the education sector**, whatever your size | VAT on digital services; possible tax on foreign digital businesses |
| **South Africa** | POPIA: register an Information Officer; strict rules for children's data | Foreign digital-service VAT registration above a revenue threshold |
| **Rwanda** | DPP Law 2021: register with NCSA; **data stays in Rwanda by default** unless authorised | Would require hosting changes |
| **Uganda** | DPPA 2019: registering with the PDPO is mandatory | |

Before entering any country:
- [ ] Register with its data-protection regulator.
- [ ] Check its rules on children's data and data residency against the hosting setup.
- [ ] Check foreign digital-service VAT/tax registration.
- [ ] Check Paystack (or another processor) supports payouts to schools there.
- [ ] Localise the Terms, Privacy Policy and DPA.

---

## Suggested order

1. [ ] Ownership check (§0)
2. [ ] CAC Ltd → TIN → corporate bank account (§1, §2)
3. [ ] File the trademark (§5)
4. [ ] Engage a DPCO: NDPC registration, privacy policy, DPA template, DPIA (§3)
5. [ ] Finish D12 (Terms and Privacy) with the DPCO's drafts, and wire them into the product (§3)
6. [ ] Paystack and Meta business verification with the CAC documents (§4, §5)
7. [ ] Accountant: VAT position and annual returns (§2)
8. [ ] Other countries only when a school there wants to sign
