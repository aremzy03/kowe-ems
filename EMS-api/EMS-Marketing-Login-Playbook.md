# Kowe Log In From kowe.app — Coding Agent Prompt Playbook

**Purpose:** Give staff, parents and owners one obvious way in from the marketing site. **Log in** on kowe.app opens `kowe.app/login`. There they type their school's web address and are sent to that school's own login page (`{slug}.kowe.app/login`). kowe.app remembers the school on that device, so next time it is one tap: **Continue to Bright Stars Academy**. Passwords, 2FA and sessions stay where they are today: in the tenant app, on the school's own address.

**Finding a school by name** is its own playbook: `EMS-School-Name-Search-Playbook.md` (decided 2026-12-16 after the second /impeccable critique).

**Out of scope (later):** finding a school by email ("email me my schools"), typing a password on kowe.app, school logos on kowe.app.

**Written against the code as of 2026-12-16** (branch `development`, after the Self-Serve Signup playbook). Every "existing" reference below was checked against the code; re-check if the code has moved on.

---

## What already exists (do not rebuild)

| Piece | Where | Notes for this playbook |
|---|---|---|
| School finder | `apps/marketing/src/components/SchoolFinder.tsx` (dark, footer only), shown when `SCHOOLS_LIVE` | Normalises and checks the typed address client-side, then `window.location.assign(schoolLoginUrl(slug))`. It never asks the API whether the school exists, and `schoolLoginUrl` (`src/lib/site.ts`) hard-codes `https://{slug}.{SCHOOL_DOMAIN}/login`, which is wrong locally (`http`, port 3000). Replaced by D4–D6. |
| Nav login link | `apps/marketing/src/app/page.tsx` → `SiteNav`, `href="#school-login"` when `SCHOOLS_LIVE` | Becomes `/login` (D7). |
| Flags | `src/lib/site.ts` → `SCHOOLS_LIVE` (`NEXT_PUBLIC_SCHOOLS_LIVE`), `SIGNUP_OPEN` (`NEXT_PUBLIC_SIGNUP_OPEN`), `API_URL` (`NEXT_PUBLIC_API_URL`) | D2 combines the first two. |
| Signup API client | `src/lib/signup-api.ts` → `call()` (fetch, `credentials: "omit"`, friendly 429 and network errors, `SignupError`) | Reuse `call()` for the lookup; don't write a second fetch wrapper. |
| `/start` page shell | `src/app/start/page.tsx` (header with logo + "Back to kowe.app", `noindex` when closed, `SignupClosed`) and `src/components/signup/controls.tsx` (`TextField`, `PrimaryButton`, `FieldError`, `FormAlert`, `linkClass`, `fieldClass`) | `/login` uses the same shell and controls so the two pages read as one family. |
| Signup hand-off | `src/components/signup/StartFlow.tsx` → `Building` (on `ready`, `window.location.assign(welcome_url)`) | Remembers the new school before leaving (D5). |
| Slug → school | `platform_admin/tenancy.py` → `resolve_tenant_from_slug(slug)` (returns **active** tenants only; accepts slug, full domain or schema name), `tenant_slug_for(tenant)`, `frontend_origin_for_tenant(tenant)` (honours `TENANT_FRONTEND_ORIGIN_TEMPLATE`, so it is right locally, on staging and in production) | The lookup is built from these three. |
| Tenant routing | `platform_admin/middleware.py` → `_PUBLIC_PATH_PREFIXES` | The new `/api/schools/` prefix goes here: no school is chosen by header for a lookup. |
| Throttles | `accounts/throttles.py` → `ClientIPMixin`; `platform_admin/signup_views.py` → `SignupCheckThrottle` (pattern to copy); rates in `REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']` | New scope `school_lookup`. |
| Tenant login page | `apps/tenant/src/app/(auth)/login/page.tsx` | Already reads `?email=`, `?next=`, `?continue=`. Gains a "Not your school?" link (D8). |
| Analytics | marketing `src/lib/analytics.ts` → `track(event, props)` | Events in D9. |

---

## Decisions (settled in conversation; change here first, then everywhere below)

**D1 — kowe.app finds the school; the school signs you in.** kowe.app never shows a password field. It sends the visitor to `{school_origin}/login`, where today's login, 2FA, reset and parent sign-up all already live. One login surface to secure, and nothing about sessions changes.

**D2 — When login shows.** New `LOGIN_OPEN = SCHOOLS_LIVE || SIGNUP_OPEN` in `src/lib/site.ts`: once owners can create schools, their staff need a way in. `/login` is always built (static export). With `LOGIN_OPEN` off it only says "School logins open here when Kowe launches." and links home, and is `noindex` (same pattern as `/start`).

**D3 — The lookup.** `GET /api/schools/lookup/?slug=` (public, `AllowAny`, no auth, throttle scope `school_lookup`, default `60/min` per IP, env `SCHOOL_LOOKUP_THROTTLE_RATE`). It runs `resolve_tenant_from_slug` on the input (cut to 80 chars) and returns:
- found and active → `200 {slug, school_name, login_url}`, where `slug = tenant_slug_for(tenant)` and `login_url = frontend_origin_for_tenant(tenant) + "/login"`;
- anything else (unknown, inactive, empty, malformed) → `404 {detail: "We couldn't find a school at that address."}`.

Inactive schools look exactly like unknown ones. School addresses are public by nature (they are web addresses) and the signup address check already says whether one is taken, so this reveals nothing new. Add `/api/schools/` to `_PUBLIC_PATH_PREFIXES`.

**D4 — The `/login` page.** Same shell as `/start` (header, logo, "Back to kowe.app"), **medium intensity**: one framed card, not the four-step desk.
- Heading "Log in to your school". Sub-line: "Find your school, then sign in on its own page." (It used to say "Type your school's Kowe address", which also showed above the remembered card, where there is nothing to type.)
- One field, labelled **"School name or address"** (corrected 2026-12-16 by `EMS-School-Name-Search-Playbook.md`, D6–D7). It is a combobox: after 3 letters and a 300 ms pause, up to three schools whose name holds every typed word show under the field (name, then `{state} · {address}`), and picking one remembers it and opens its sign-in page. The `.{SCHOOL_DOMAIN}` suffix only shows while the value looks like an address (no spaces, not a link). Hint: "Start typing the name, or paste the link your school sent you." `readSchoolAddress` in `site.ts` still reads what Continue gets: a link or host on any domain gives the host's first part; a name is made into an address; anything else is used as the address.
- Button "Continue". With exactly one school listed, it opens that school. With several listed and a name typed, it asks for a pick. Otherwise it does the address lookup (D3): "Looking for {slug}.{SCHOOL_DOMAIN}…", then found → remember (D5) → `window.location.assign(login_url)`. 404 → field error (announced): for an address, "We couldn't find a school at {slug}.{SCHOOL_DOMAIN}. Check the spelling, or ask your school for its Kowe address."; for a name, "No school on Kowe matches "{typed}". Check the spelling, or ask your school's admin or bursar for its Kowe address." Nothing usable typed → "Type your school's name or its address, the part before .{SCHOOL_DOMAIN}." 429 or network errors on the lookup → the `call()` message in a `FormAlert`; a failed search shows nothing.
- Under the card (hidden while the remembered card shows): "Can't find it? Your school's admin or bursar can tell you its Kowe address. It's also in every Kowe email and WhatsApp message from your school." When `SIGNUP_OPEN`: "Running a school that isn't on Kowe yet? **Get started**" → `/start`.
- `?school=` on the URL pre-fills the field (so other pages can link straight here).

**D5 — Remember the school on this device.** `localStorage` key `kowe.lastSchool` = `{slug, schoolName, loginUrl, savedAt}`. No personal data. Written on a successful lookup (D4) and by `/start` just before the hand-off (`Building`, when `ready`: slug and school name from the form, `loginUrl` = `school_url + "/login"`).
- On `/login`, when a remembered school exists, the card shows it first: the school name, its address in mono, a primary **Continue to {schoolName}** button (goes straight to `loginUrl`, no lookup), and a quiet line "Saved on this device. **Not your school? Find another**", whose link shows the field without forgetting anything: the line above it reads "{school} stays saved until you open a different school. **Back to {school}**", and Back returns focus to the Continue button. Opening another school replaces the saved one (corrected 2026-12-17, after the fourth critique).
- One school only (the last one). A stored value that fails to parse is dropped silently.
- Render the remembered state only after mount (hydration-safe). Never pre-render it into the static HTML.

**D6 — One finder, not two.** `SchoolFinder.tsx` is replaced by the `/login` page and removed. `schoolLoginUrl` goes with it: the API's `login_url` is the only source of the school's origin.

**D7 — Links into `/login`.**
- Nav: when `LOGIN_OPEN`, "Log in" (wording as today, "Log in to your school" from `sm`) → `/login`.
- Footer: the finder's place becomes a short "Log in to your school" block: one line of copy plus a link → `/login`. The footer grid keeps today's two-column layout when `LOGIN_OPEN`.
- `/start` screen 1: under the card, "Already have a school on Kowe? **Log in**" → `/login` (only when `LOGIN_OPEN`).

**D8 — The tenant login page links back.** New optional tenant build variable `NEXT_PUBLIC_MARKETING_URL` (`https://kowe.app`; locally `http://localhost:3002`). When set, the tenant login page shows a quiet "Not your school? Find yours" link → `{NEXT_PUBLIC_MARKETING_URL}/login`. Unset hides it. Nothing else on the tenant login page changes.

**D9 — Analytics** (marketing, `track`): `school_lookup` (`{found: boolean}`), `school_login_continue` (`{remembered: boolean}`), `school_find_another`. The slug is fine as a property; never the school name.

**D10 — Look and words.** Paper Brutalism at medium intensity (DESIGN.md intensity dial: auth/onboarding up, dense data down). Mobile first: the field and button are full width on phones, with tap targets ≥ 44 px. Kalam is not used here.

---

## Primer — paste this once at the start of the session

```
You are working on Kowe (EMS), a multi-tenant school management SaaS for Nigerian
K-12 schools. Monorepo: EMS-api/ (Django, DRF, django-tenants) and EMS-frontend/
(npm workspaces: apps/tenant, apps/platform, apps/marketing).

We are adding "log in to your school" on kowe.app. Read
EMS-api/EMS-Marketing-Login-Playbook.md in full first: the "What already exists"
table and Decisions D1–D10 are binding. If the code disagrees with the playbook,
stop and tell me; don't guess.

Rules:
- kowe.app never takes a password (D1). It finds the school and sends the visitor
  to the school's own /login.
- Tenant is resolved from X-Tenant-Slug or the JWT claim, never from Host (Option B).
  The lookup is public: /api/schools/ goes in _PUBLIC_PATH_PREFIXES.
- Reuse the helpers named in the playbook (resolve_tenant_from_slug,
  frontend_origin_for_tenant, the signup call() wrapper and controls). Don't copy them.
- The marketing site is a static export: no server code, no secrets.
- Every prompt ends with its tests passing and the existing suite still green
  (pytest -q in EMS-api; npm run lint and build for any frontend app you touched).
- Design system: EMS-frontend/DESIGN.md and globals.css (Paper Brutalism). Use the
  /impeccable skill for UI work.
- Commit on the development branch only, one commit per prompt.
```

---

## Prompt 1 — `GET /api/schools/lookup/`

1. A view per D3 (new module `platform_admin/lookup_views.py`, or next to the signup views if that reads better), URL `api/schools/lookup/` in `config/urls.py`, `/api/schools/` in `_PUBLIC_PATH_PREFIXES`.
2. Throttle class `SchoolLookupThrottle` (`ClientIPMixin` + `SimpleRateThrottle`, scope `school_lookup`); rate in `DEFAULT_THROTTLE_RATES`, env-overridable; pinned in `config/settings/test.py` like the signup scopes.
3. Bruno: `bruno/Login/01 Lookup School.bru` (`{{tenantSlug}}` → 200, asserts `login_url` ends in `/login`) and `02 Lookup Unknown.bru` (→ 404).

**Verify:** tests for found (slug, full domain and schema name all resolve; `login_url` comes from `frontend_origin_for_tenant`), unknown → 404, inactive → 404 with the same body, empty or junk → 404, no `X-Tenant-Slug` needed, and the throttle scope is wired. Full `pytest -q` green.

---

## Prompt 2 — Marketing `/login`

1. `src/lib/site.ts`: `LOGIN_OPEN` (D2). `readSchoolAddress` and `looksLikeLink` per D4 (they replaced `normaliseSlug`). Remove `schoolLoginUrl` (D6).
2. `src/lib/school-lookup.ts`: `lookupSchool(slug)` on top of `call()` from `signup-api.ts` (export `call` if needed); `rememberSchool`, `rememberedSchool`, `forgetSchool` (D5).
3. `src/app/login/page.tsx` + `src/components/login/LoginFlow.tsx` per D4 and D5, with metadata "Log in to your school — Kowe" and `noindex` when `LOGIN_OPEN` is off. Reuse `components/signup/controls.tsx` (move it to a shared folder if both flows now use it).
4. Links per D7: nav, footer (remove `SchoolFinder.tsx`), `/start` screen 1. `/start`'s `Building` calls `rememberSchool` on `ready`.
5. PostHog events per D9.

**Verify:** lint; two static builds (both flags off, and `NEXT_PUBLIC_SCHOOLS_LIVE=true`) and check `out/login.html` in each. In the browser against the local API (`NEXT_PUBLIC_SCHOOL_DOMAIN=localhost`): `testacademy` → `testacademy.localhost:3000/login`; a pasted `http://testacademy.localhost:3000/login` works too; an unknown address shows the D4 error; back on `/login` the remembered card offers "Continue to Test Academy", and "Not your school?" clears it. Check at 360 px.

---

## Prompt 3 — Tenant link back, docs

1. Tenant app: `NEXT_PUBLIC_MARKETING_URL` and the "Not your school? Find yours" link on the login page (D8). Add it to the tenant `.env.example` and the deploy workflow's build args.
2. `EMS-api/DEPLOYMENT.md`: `SCHOOL_LOOKUP_THROTTLE_RATE` (API), `NEXT_PUBLIC_MARKETING_URL` (tenant build, GitHub Environment variable), and a note that `NEXT_PUBLIC_SCHOOLS_LIVE` is implied by `NEXT_PUBLIC_SIGNUP_OPEN` for the login link.
3. `CLAUDE.md` "Current state": one bullet for this playbook.

**Verify:** tenant lint and type check; the link shows with the variable set and is absent without it. Full `pytest -q` green.

---

## After completing this playbook

- [ ] On a phone, kowe.app → Log in → type the address → the school's login page, with no zoom or overflow.
- [ ] The second visit offers "Continue to {school}" and goes straight there.
- [ ] A new owner who finishes `/start` and later comes back to kowe.app is offered their school.
- [ ] An inactive school's address gets the same "couldn't find" message as a misspelt one.
- [ ] With both flags off, kowe.app looks exactly as before (no login link), and `/login` only says logins open at launch.
