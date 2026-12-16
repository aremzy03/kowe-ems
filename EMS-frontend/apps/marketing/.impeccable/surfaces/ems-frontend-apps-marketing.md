---
version: 1
slug: "ems-frontend-apps-marketing"
primary_target: "EMS-frontend/apps/marketing"
related_targets: []
---

# Marketing landing page (kowe.app)

**Mode:** Persuade. **Surface:** one long page at the root of `kowe.app`, plus a "Log in to your school" finder that sends people to `{slug}.kowe.app/login`.

## Audience, job, action
- Visitor: Nigerian private primary/secondary school proprietors and principals, mostly arriving on a phone from a WhatsApp link.
- Action: join the pilot list. Kowe is in beta; pilot schools use it free. Nothing else is promised.
- Sign-ups: Tally embed (form URL pending from the user; placeholder slot until then). Contact: WhatsApp link + email (pending from the user).
- Voice: plain English with local detail (JSS 2A, 2025/2026 session, first term, CA, broadsheet, PTA levy, ₦).

## Proof and constraints
- No testimonials, customer counts, speed figures or prices. All names, marks and ₦ amounts are demo data and labelled as such.
- Role tabs use real screenshots from the running app, taken on the local `demo` tenant (Kowe Academy, seeded demo data). Do not claim 2FA (currently deferred), offline use, OCR, USSD, or NEMIS links.
- Mobile-first, light JS, fast on Nigerian mobile data.

## Direction contract

THESIS: One record moves through four desks (teacher, admin, parent, bursar) with no re-typing; the page is that relay. It refuses the split hero (copy beside a laptop screenshot) and the row of equal feature cards.

OWN-WORLD: Paper Brutalism at full marketing intensity: cream ruled paper, charcoal-plum ink, indigo #5B3DE8 actions, coral #FF7A45 emphasis, mono role stamps, 3px ink desk frames with hard 7px shadows, kraft table heads, Kalam only for one signed aside.

STORY: A proprietor sees one 52/60 mark go from the teacher's sheet to a published report card to the parent's phone, with fees on the same record. They believe it removes compiling and chasing, and they join the free pilot.

FIRST VIEWPORT: Nav (Ọ Tile mark, section anchors — What changes, Roles, Fees, Your data — since all role detail lives in one tabbed Roles section; Log in to your school; Join the pilot). Headline left at about two-thirds width, short lede plus primary "Join the pilot" button right. Below, the full-width four-desk strip; the 52/60 chip travels Teacher → Admin (publish) → Parent (WhatsApp) while the Bursar desk shows the fee balance. On phones the desks stack and the relay plays top to bottom.

PRIMARY CTA: one call to action everywhere (nav, hero, after Fees, closing band), driven by `NEXT_PUBLIC_SIGNUP_OPEN`. Off: "Join the waitlist" → `#waitlist` (Tally form + WhatsApp). On: "Get started" → `/start` (self-serve sign-up), and the closing band becomes "Ready when you are." with a "Prefer to talk first?" WhatsApp/email side. The `#waitlist` anchor stays either way.

FORM: Surface structure 7 of 7 on the ordered list ("One mark, four desks"), dealt by the roll and locked by the user. seed:03e7b92df562c3e5

Signature interaction: the relay. The mark is typed into the teacher's cell, the admin presses Publish, the WhatsApp bubble arrives, the report card stamps "3rd of 34"; it plays once on load, replays on request, and shows the finished state under reduced motion.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Unresolved
- Tally form URL, WhatsApp number, contact email.
