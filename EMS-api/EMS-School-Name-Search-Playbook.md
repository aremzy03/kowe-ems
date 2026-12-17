# Kowe Find a School by Name — Coding Agent Prompt Playbook

**Purpose:** Let a parent or teacher who only knows the school's name find it on `kowe.app/login`. Today the page turns a typed name into an address ("Bright Stars Academy" → `bright-stars-academy`) and asks whether that address exists, so it fails whenever the school chose a shorter address (`brite-stars`). After this playbook, schools show under the field as you type: name, state and address. Tap one to go to that school's own sign-in page.

**Why now:** the second /impeccable critique of `/login` (2026-12-16) rated this its top issue (P1): the page invites a name but can't search by one. This reverses the "a directory or search of schools by name" line in the Marketing Login playbook's out-of-scope list. That line now points here.

**Out of scope (later):** misspelling tolerance (`pg_trgm`, see D2), towns or LGAs, school logos in results, searching by the owner's email, and any search on the platform app beyond what it has today.

**Written against the code as of 2026-12-16** (branch `development`, after commit `9d1973d`). Every "existing" reference below was checked against the code. Re-check if the code has moved on.

---

## What already exists (do not rebuild)

| Piece | Where | Notes for this playbook |
|---|---|---|
| Address lookup | `platform_admin/lookup_views.py` → `SchoolLookupView` (`GET /api/schools/lookup/?slug=`, `AllowAny`, no auth, `SchoolLookupThrottle` scope `school_lookup`), routes in `platform_admin/lookup_urls.py`, mounted at `api/schools/` in `config/urls.py`; tests `platform_admin/test_school_lookup.py` | Stays as is. The search sits beside it (D3) and copies its shape: same throttle mixin, same response fields plus `state`. |
| Tenant | `platform_admin/models.py` → `Tenant` (`school_name`, `is_active`, `created_via`, `created_at`). Latest migration `0008_school_signup_held_slug` | Gains `state`, `listed_by_name` and `search_name` (D1, D4). |
| School creation | `platform_admin/services.py` → `create_school(*, school_name, slug, actor, created_via, audit_details=None, signup=None)`; platform path `provision_tenant(...)` (called from `PlatformTenantListView.post` with `TenantProvisionSerializer`); self-serve path `platform_admin/signup.py` → `provision(signup_id)` | `create_school` takes an optional `state`; self-serve passes `signup.state` (D1). |
| States | API: `platform_admin/signup.py` → `NG_STATES` (36 states and the FCT, as stored). Marketing: `src/lib/ng-states.ts` (same list) | Move the API list to `platform_admin/states.py` and import it from `signup.py` (D1). |
| Platform school edit | `PlatformTenantDetailView.patch` (`{school_name?, is_active?}`); UI `apps/platform/src/components/tenants/CreateTenantModal.tsx`, `apps/platform/src/app/(app)/tenants/[id]/page.tsx`, client `apps/platform/src/lib/api/platform.ts` | Gains `state` (D5). |
| School profile | `academics/school_profile.py` → `SchoolProfileSerializer` / `SchoolProfileView` (`GET` any member, `PATCH` admin); page `apps/tenant/src/app/(staff)/admin/school/page.tsx` ("School profile" card) | Gains `state` and `listed_by_name`, stored on the school's `Tenant` (D5). |
| `/login` page | `apps/marketing/src/components/login/LoginFlow.tsx`; `src/lib/school-lookup.ts` (`lookupSchool`, `rememberSchool`, `rememberedSchool`, `forgetSchool`); `src/lib/site.ts` (`readSchoolAddress`, `looksLikeLink`, `isValidSlug`); `call()` in `src/lib/signup-api.ts` | The field becomes a combobox (D6). The remembered card, the address path and the error copy for links stay. |
| Analytics | marketing `src/lib/analytics.ts` → `track(event, props)` | Events in D8. |

---

## Decisions (settled in conversation 2026-12-16; change here first, then everywhere below)

**D1. Where the data lives.** Three new fields on `Tenant` (public schema), migration `0009_tenant_name_search`:
- `state = CharField(max_length=40, blank=True)`: one of `NG_STATES`, or empty. Self-serve schools get it at creation from `signup.state`. Platform-created schools get it from an optional field (D5). Empty is allowed and simply not shown.
- `listed_by_name = BooleanField(default=True)` (D4).
- `search_name = CharField(max_length=255, blank=True, editable=False)`: the name normalised for search (D2), set in `Tenant.save()` whenever `school_name` is set. The migration backfills existing rows. Data is pre-launch, but the backfill is one `RunPython` line, so keep it.
- Move `NG_STATES` to `platform_admin/states.py`. `signup.py` and every new validator import it from there.

**D2. Matching: every word must appear.**
- Normalise both the stored name and the query the same way, with `normalise_for_search(text)` in `platform_admin/search.py`:
  1. lowercase, then NFKD;
  2. drop combining marks, so "Ọ̀run" → "orun";
  3. drop apostrophes and full stops, so "St. Mary's" → "st marys";
  4. `&` → " and ";
  5. any other non-alphanumeric character → a space;
  6. collapse spaces.
- Split the query into words. A school matches when **every** query word is a substring of its `search_name` (`search_name__contains` per word, ANDed).
- Words of one letter are ignored, unless they are the only word. A query whose words add up to fewer than 3 letters returns nothing.
- Order: names that **start with** the first query word first, then alphabetical by `school_name`.
- At most **3** results. No count of further matches, ever.
- No Postgres extension. Misspellings ("brite" for "bright") will not match. That is the accepted trade-off; `pg_trgm` is listed under out of scope.

**D3. The endpoint.** `GET /api/schools/search/?q=`, in `lookup_views.py` beside the lookup, routed in `lookup_urls.py`:
- Access: public, `AllowAny`, `authentication_classes = []`, no tenant header (`/api/schools/` is already in `_PUBLIC_PATH_PREFIXES`).
- Throttle: new scope `school_search`, default `40/min` per IP, env `SCHOOL_SEARCH_THROTTLE_RATE`, also added to `config/settings/test.py`.
  - As-you-type with a 300 ms pause (D6) sends about one request per word typed. 40/min is comfortable for a person and too slow to page through every school.
- Input: `q` is cut to 80 characters before normalising.
- Response: always `200 {results: [...]}`, empty when nothing matches or the query is too short. It never 404s and never says why. Each result is `{slug, school_name, state, login_url}`, with `slug`/`login_url` built exactly as the lookup builds them (`tenant_slug_for`, `frontend_origin_for_tenant`).
- Filter: `is_active=True`, `listed_by_name=True`, never the public schema.
- Headers: `Cache-Control: no-store`.

**D4. Exposure: listed by default, admins can opt out.**
- Every active school is findable by name unless its admin turns off **"Let people find {school} by name on kowe.app"** (D5). Paused schools never appear.
- Opting out hides the school from **name search only**. Its address still works in the lookup, because an address is public by nature: it is a web address.
- What a result reveals: name, state, address. All three are already public for any school that shares its link. Nothing about size, members or dates.

**D5. Setting state and the opt-out.**
- **Tenant app:** `SchoolProfileSerializer` gains `state` (choice of `NG_STATES` or empty) and `listed_by_name` (boolean). Both are read from and written to `connection.tenant`, not to `SchoolProfile`.
  - `GET` stays any member; `PATCH` stays admin.
  - Writing them does **not** regenerate report cards (they aren't in `PRINTED_FIELDS`).
  - Save with `Tenant.objects.filter(pk=connection.tenant.pk).update(...)`, so nothing else on the tenant row is touched.
- **Tenant app page** (`/admin/school`): in the "School profile" card, a **State** select (empty option "Not set"), and below the card a short "Finding {school}" card with one checkbox:
  - checkbox label: "Let people find {school} by name on kowe.app";
  - hint: "Parents and staff can type the school's name on kowe.app/login and pick it from a list. When off, they need the address: {slug}.kowe.app."
  - It uses the existing UI kit and the dashboard intensity (low).
- **Platform app:**
  - `TenantProvisionSerializer` and `PlatformTenantDetailView.patch` accept an optional `state`.
  - `CreateTenantModal` gets an optional State select.
  - The tenant detail page shows the state and lets the operator change it, the same way it edits the name.
  - The platform does not touch `listed_by_name`: that is the school's choice.

**D6. `/login`: an accessible combobox, results as you type.**
- **Field:**
  - Label: "School name or address".
  - Hint: "Start typing the name, or paste the link your school sent you."
  - Show the `.{SCHOOL_DOMAIN}` suffix only when the value is clearly an address: no spaces, not a link, and either a hyphen in it or a name search that found nothing. A one-word name ("Greenfield") shows no suffix while it is being searched.
  - `inputmode` changes from `url` to `text`, keeping `autocapitalize="off"` and `spellcheck={false}`.
- **When it searches:**
  - After the user stops typing for **300 ms**, with at least 3 letters, and only when the value isn't a link.
  - Cancel the previous request (`AbortController`) when a new one starts, and ignore late answers.
  - Cache answers by normalised query for the page's lifetime.
- **Pattern (WAI-ARIA combobox with listbox):**
  - The input has `role="combobox"`, `aria-autocomplete="list"`, `aria-expanded` and `aria-controls` pointing at a `role="listbox"` that sits directly under the field, inside the card.
  - Each result is a `role="option"`, showing the school name (Space Grotesk, bold), then `{state} · {slug}.{SCHOOL_DOMAIN}` in JetBrains Mono at `ink/75`. The state and its dot are left out when empty.
  - The ↓/↑ keys move `aria-activedescendant`; Esc and Tab close the list; Enter on a highlighted option picks it.
  - The list sits in the page flow (it never covers Continue) and closes on a pointer-down **outside the form**, not on blur, so a tap on Continue never collapses the list and moves the button out from under the finger.
  - On a phone (under 640 px), focusing the field scrolls its label to the top after 250 ms, so the list shows above the on-screen keyboard.
  - Tapping an option picks it. Options are at least 48 px tall.
  - Matched words are **not** highlighted (keeps the craft simple and the contrast honest).
- **Picking a result:** `rememberSchool({slug, schoolName, loginUrl})`, then `window.location.assign(login_url)`, with the button busy label "Opening {school}…". The same path as a found lookup.
- **Continue (Enter with nothing highlighted)** acts on what the name search found for the text now in the field, whether or not the list is open. If the search hasn't answered yet, Continue runs it first (busy label "Searching…").
  - One match, or a match whose address or name equals what was typed (ignoring case and punctuation): open it.
  - Several: reopen the list with nothing highlighted, and say "{n} schools match. Pick yours from the list." in the hint line (medium weight) and the live region. No address guess, and a second Enter can't open an arbitrary school.
  - None: the address path (`readSchoolAddress` → lookup), so a typed or pasted address still works. Its not-found errors:
    - a name: "No school on Kowe is called "{typed}". Check the spelling, or ask your school's admin or bursar for its Kowe address.";
    - a link: "That link doesn't lead to a school on Kowe. Ask your school to send it again.";
    - an address: unchanged.
  - The search failed (offline, rate-limited): never blame the spelling. The lookup still runs; if it 404s: "We couldn't search school names just now. Check your connection and try again, or paste the link your school sent you."
  - (Corrected 2026-12-17 after the third /impeccable critique: Continue used to read only the open list, so a closed list or a one-word name fell through to "not found" beside matching schools.)
- **Announcements:** a visually hidden `aria-live="polite"` line says "3 schools found", "1 school found" or "No schools found", once per finished search, not on every key. Nothing is announced while typing.
- **While searching:** no spinner inside the list. If a search takes longer than 300 ms, the hint line under the field reads "Searching…". A failed or rate-limited search says so in that line ("Couldn't search school names just now. You can still type the address or paste the link.") and in the live region.
- **No-match line** under the field: "No school by that name. Check the spelling, or try its address." For one word with no hyphen: "No school is called "{typed}". If that's your school's address, press Continue." A hyphenated word is an address and gets no line.
- **Three results** (the API limit): the hint reads "Showing 3 schools. Not there? Add another word from its name."
- **Highlight:** only the arrow keys move it; hover is a light tint, so a resting pointer never changes what Enter picks.
- **Remembered card:** its link reads "Not your school? Find another". "Find another" keeps it saved: "{school} stays saved until you open a different school. **Back to {school}**" (corrected 2026-12-17).
- **The remembered card (D5 of the login playbook)** is unchanged: it shows first, and "Not your school? Use another address" reveals the combobox.

**D7. Words.**
- Heading and lede stay: "Log in to your school" / "Find your school, then sign in on its own page."
- The help line under the card becomes: "Can't find it? Your school's admin or bursar can tell you its Kowe address. It's also in every Kowe email and WhatsApp message from your school."
- Hide that help line while the remembered card shows (critique P3).

**D8. Analytics** (marketing, `track`):
- `school_search` `{results: 0|1|2|3}`, once per finished search, debounced the same way;
- `school_search_pick` `{position: 1|2|3}`;
- the existing `school_lookup` / `school_login_continue` stay.
- **Never send the typed text**: a parent may type a child's name by mistake. `slug` is fine on `school_search_pick`.

**D9. Look.** Paper Brutalism at the login page's medium intensity:
- The listbox is part of the card: a 2px ink border joined to the field's bottom edge, `bg-paper-field`, no shadow of its own.
- The highlighted option is filled indigo (`bg-accent-1`) with white text, never coral (coral means fee-due in DESIGN.md). No one-sided border: the /impeccable detector flags that as a "side-tab" (corrected 2026-12-16 during Prompt 4).
- No eyebrow labels, no emoji. Contrast ≥ 4.5:1 for every line, and focus is always visible.
- Reduced motion: the list appears without animation either way.

---

## Primer — paste this once at the start of the session

```
You are working on Kowe (EMS), a multi-tenant school management SaaS for Nigerian
K-12 schools. Monorepo: EMS-api/ (Django, DRF, django-tenants) and EMS-frontend/
(npm workspaces: apps/tenant, apps/platform, apps/marketing).

We are adding "find your school by name" to kowe.app/login. Read
EMS-api/EMS-School-Name-Search-Playbook.md in full first: the "What already
exists" table and Decisions D1–D9 are binding. Also skim
EMS-api/EMS-Marketing-Login-Playbook.md (the page this extends). If the code
disagrees with the playbook, stop and tell me; don't guess.

Rules:
- Commit on the `development` branch only, one commit per prompt, never push.
- Never create real schools or accounts outside tests; local test accounts are
  for localhost only.
- UI work follows the /impeccable craft floor: no eyebrow labels, no gradient
  text, SVG icons not emoji, reduced motion respected, contrast >= 4.5:1,
  visible focus (Tailwind v4: use focus-visible:outline-solid, not
  focus-visible:outline, after outline-none).
- Finish each prompt's verification before moving on, and report what you ran.
```

---

## Prompt 1 — API: tenant fields and the search endpoint

```
Implement D1–D4 of EMS-api/EMS-School-Name-Search-Playbook.md in the API.

1. platform_admin/states.py: move NG_STATES there from signup.py; signup.py
   imports it (no behaviour change).
2. platform_admin/search.py: normalise_for_search(text) per D2, and
   search_schools(query) -> list[Tenant] (D2's matching, ordering, limit 3,
   filters from D3).
3. Tenant: add state, listed_by_name, search_name (D1); set search_name in
   save(). Migration 0009_tenant_name_search with a RunPython backfill.
4. create_school(..., state="") stores a valid state (else ValidationError
   {'state': 'Choose a state.'}); provision() passes signup.state.
5. SchoolSearchView at GET /api/schools/search/?q= per D3, throttle scope
   school_search (base.py env SCHOOL_SEARCH_THROTTLE_RATE default 40/min;
   test.py too), Cache-Control: no-store.

Tests (platform_admin/test_school_search.py, TenantTestCase like
test_school_lookup.py; make extra tenants only inside tests):
- normalise_for_search: case, accents ("Ọ̀run"), "St. Mary's", "&", punctuation.
- "bright stars" finds "Bright Stars Academy"; "stars bright" too; "academy
  bright" too; "bright moon" doesn't.
- Fewer than 3 letters -> []; one-letter words ignored unless alone.
- Starts-with ordering; never more than 3; no count field.
- Inactive, listed_by_name=False and the public schema never appear.
- Each result has slug, school_name, state, login_url matching the lookup's.
- Anonymous, no tenant header -> 200; 41st request in a minute -> 429.
- A self-serve provision stores signup.state on the tenant.
Run: pytest platform_admin -q, then the whole suite.
```

**Verify:** the suites pass. `curl 'localhost:8000/api/schools/search/?q=test'` returns Test Academy with its `login_url`. `?q=te` returns `{"results": []}`.

---

## Prompt 2 — API: state and the opt-out, for schools and the platform

```
Implement D5's API half.

1. academics/school_profile.py: SchoolProfileSerializer gains state and
   listed_by_name, read from and written to connection.tenant (update() on
   Tenant.objects.filter(pk=...)); state must be in NG_STATES or "". They do
   not trigger report-card regeneration.
2. platform_admin: TenantProvisionSerializer and PlatformTenantDetailView.patch
   accept optional state (same validation); _tenant_row includes state.
3. Update the module docstrings that list these endpoints' fields.

Tests: admin PATCH sets both and search reflects it at once; a teacher's PATCH
is 403; a bad state is 400 with {'state': ...}; the platform create and patch
store state; listed_by_name=False hides from search but /lookup/ still finds
the school by address.
```

**Verify:** the suites pass. Turning `listed_by_name` off for Test Academy through the API makes it vanish from `/search/?q=test` while `/lookup/?slug=testacademy` still answers 200. Turn it back on.

---

## Prompt 3 — Tenant and platform UI for state and the opt-out

```
Implement D5's UI half.

Tenant app, apps/tenant/src/app/(staff)/admin/school/page.tsx:
- State select in the School profile card ("Not set" first, then NG states).
- A "Finding {school}" card with the checkbox and hint from D5; saving uses the
  existing profile PATCH and the page's existing save/feedback pattern.
- Types in the tenant API client for state and listed_by_name.

Platform app:
- CreateTenantModal: optional State select.
- tenants/[id] page: show State; edit it the way school_name is edited.
- Types in apps/platform/src/lib/api/platform.ts.

Low intensity (dashboard), existing UI kit only. Lint and tsc both apps.
```

**Verify:**
- Signed in locally as the testacademy admin (localhost only), set the state to Lagos and save. Reload: the value is kept.
- Untick the checkbox; `/api/schools/search/?q=test` no longer lists the school. Tick it again.
- On the platform app, the school's detail page shows Lagos.

---

## Prompt 4 — `/login`: the combobox

```
Implement D6–D9 in apps/marketing.

1. src/lib/school-lookup.ts: searchSchools(q, signal) using call() ->
   FoundSchool[] (add state to FoundSchool); a module-level Map cache keyed by
   the normalised query (lowercase, collapse spaces is enough client-side).
2. LoginFlow.tsx: the field becomes the combobox from D6 (debounce 300 ms,
   3-letter minimum, AbortController, keyboard, aria-activedescendant,
   listbox inside the card, live count line, "Searching…" after 600 ms).
   Picking an option = remember + go. Continue keeps the address path; one
   visible result opens directly. New not-found copy for names (D6).
3. Copy from D7; hide the help line under the remembered card.
4. track() events from D8 — never the typed text.
5. Update the Marketing Login playbook's D4 (field label, hint, copy) to
   match.

Craft floor applies. Run impeccable detect on src/components/login, eslint,
tsc.
```

**Verify** (local stack, Test Academy listed):
- Type "test aca" and wait: one option shows "Test Academy", with "Lagos · testacademy.localhost" if Prompt 3 set the state. The live line says "1 school found".
- Use ↓ then Enter: you land on Test Academy's sign-in page, and the school is remembered.
- Type "brite stars": "No schools found", and Continue shows the name not-found copy.
- Paste `http://testacademy.localhost:3000/login`: no list, the suffix is hidden, and Continue opens it.
- Fire about 45 quick searches: no error UI, and Continue still works.
- At 375 px, options are at least 48 px tall and nothing overflows.
- Restore `kowe.lastSchool` afterwards if it changed.

---

## Prompt 5 — End-to-end check and docs

```
1. No new schools: Prompt 1's test covers self-serve state. Locally, rename
   nothing; set Test Academy's state on /admin/school and confirm /login
   shows it within one search.
2. Screen reader pass (or the accessibility tree): combobox role, expanded
   state, active option name, live count line.
3. Update CLAUDE.md "Current state" with one line for this playbook, and
   EMS-api/DEPLOYMENT.md with SCHOOL_SEARCH_THROTTLE_RATE.
```

---

## End-of-phase checklist

- [x] `GET /api/schools/search/?q=` returns at most 3 active, listed schools, with every query word matched, in the right order. Always 200 with `no-store`, throttled at 40/min per IP.
- [x] `Tenant.state`, `listed_by_name` and `search_name` exist; self-serve schools get their state at creation.
- [x] School admins can set the state and opt out on `/admin/school`; the platform can set the state.
- [x] Opting out hides a school from name search only; its address still works.
- [x] `/login` suggests schools as you type: keyboard and screen-reader friendly, 48 px options, results announced once per search.
- [x] Picking a result remembers the school and opens its sign-in page; Continue still handles addresses and links.
- [x] Analytics never carry the typed text.
- [x] Both login playbooks, CLAUDE.md and DEPLOYMENT.md updated.

Built 2026-12-16 (commits `234a0d9` through Prompt 5). Found while building: the highlighted option is an indigo fill (D9), and each option has an `aria-label` (name, state, address) so screen readers don't run the name into the state.
