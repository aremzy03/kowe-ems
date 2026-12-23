# EMS Design System — "Paper Brutalism"

A **flat paper** operating surface with **neo-brutalism as punctuation**, not as chrome.
The interface should feel like writing in a well-made notebook: cream stock, ink lines, quiet columns — then a stamped button or a status chip when something must be acted on.

**From Codecademy / Gamut (layout & flatness):** cream field, thin ink rules, a left nav with a single active bar, a content column that leads with a large heading then one wide paper card. Generous whitespace. Almost no shadow on dashboards.

**From neo-brutalism (touches only):** hard offset shadows, thicker ink, press-into-the-page physics — reserved for primary buttons, badges, empty states, auth cards, and modals.

**Paper concept:** cream base instead of stark white; ink that is soft charcoal-plum, not pure black; Kalam only on signature lines, receipts, and empty-state asides — never chrome, forms, or data.

Colors stay. Intensity moved.

---

## 1. Color tokens

| Token | Value | Role |
|---|---|---|
| `--color-ink` | `#211F26` | Text, hairline rules, neo-brutalist shadows |
| `--color-paper` | `#FBF6EC` | Page and sidebar field — warm cream |
| `--color-paper-tint` | `#F3EBDA` | Active nav wash |
| `--color-paper-card` | `#F7F1E4` | Card stock — warm sheet, lighter than the desk |
| `--color-kraft` | `#EAE3D2` | Table headers and nested wells |
| `--color-paper-field` | `#FFFDF9` | Inputs — unwritten paper, lighter than the card |
| `--color-accent-1` | `#5B3DE8` | Primary CTA fill, focus ring |
| `--color-accent-2` | `#FF7A45` | Fee-due fill and hatch |
| `--color-accent-2-ink` | `#9A4030` | Coral numeral. Same hue, dark enough for text |
| `--color-success` | `#1C9C7C` | Paid, present, approved fill and hatch |
| `--color-success-ink` | `#0E6E54` | Green numeral. Same hue, dark enough for text |
| `--color-warning` | `#F5A623` | Pending, partial, awaiting review |
| `--color-danger` | `#E14B4B` | Overdue, absent, rejected |
| `--color-rule` | `#D8D2C5` | Pencil guideline inside a sheet — row rules and dashed card headers |

- Color is categorical, never gradient.
- Status is never color alone — badge = color + label.
- Accent is for actions and state, not sidebar chrome.

## 2. Borders

| Token | Value | Use |
|---|---|---|
| `--border-hairline` | `1px solid var(--color-ink)` | Cards, sidebar, topbar, table frames, inputs — default operating chrome |
| `--border-thin` | `1.5px solid var(--color-ink)` | Dense table header rules |
| `--border-rule` | `1px solid var(--color-rule)` | Table body rows, interior guidelines |
| `--border-perforation` | `1.5px dashed var(--color-rule)` | Card headers |
| `--border` | `2px solid var(--color-ink)` | Buttons, badges, auth inputs |
| `--border-thick` | `3px solid var(--color-ink)` | Auth cards, empty states, modals |

## 3. Shadows — earned, not default

Hard offset, **zero blur**. Most of the app has **no shadow**.

| Token | Value | Use |
|---|---|---|
| `--shadow-sm` | `2px 2px 0 0 var(--color-ink)` | Badges |
| `--shadow` | `4px 4px 0 0 var(--color-ink)` | Primary / secondary / inverted buttons |
| `--shadow-lg` | `7px 7px 0 0 var(--color-ink)` | Button hover, auth cards, empty states |
| `--shadow-xl` | `10px 10px 0 0 var(--color-ink)` | Modals |

Do **not** put offset shadows on sidebar, topbar, dashboard cards, tables, or KPI tiles.

## 4. Radius

| Token | Value |
|---|---|
| `--radius-sm` | `4px` — badges, chips, inputs, cards |
| `--radius` | `6px` — buttons |
| `--radius-lg` | `8px` — auth cards, modals |

Slightly cut-paper, never pills, never 0.

## 5. Typography

| Role | Font | Use |
|---|---|---|
| Heading | Space Grotesk (600/700) | Page titles, card titles, nav labels |
| Body | Inter (400/500) | UI copy, table cells, labels — generous line-height |
| Mono | JetBrains Mono (400/700) | Admission numbers, ₦, linking codes, timestamps, KPI labels, badge stamps |
| Accent | Kalam (400/600) | Signature lines, empty-state asides, and one pinned operational aside per dashboard |

Page titles in the **content column** (not a second H1 in the topbar). Scale is product-tight: title ~1.75–2rem, not a marketing display.

## 6. Interaction

| Surface | Hover / press |
|---|---|
| Chrome, nav, cards, inputs | Background wash only. No lift. |
| `.nb-interactive` (buttons, auth role picks) | Hover `translate(-2px, -2px)` + shadow grows; press into the page, shadow none |
| Focus-visible | `outline: 3px solid var(--color-accent-1); outline-offset: 3px` |

## 7. Layout (Operate)

Codecademy-like topology:

1. **Left sidebar** (~248px) on the same cream as the page. Hairline right rule. Line icons + labels. Active item: 3px ink bar on the left + `--color-paper-tint` wash. No boxed nav buttons.
2. **Quiet top strip** — menu (mobile), session/term mono pill. No duplicate page title.
3. **Content column** — max ~72rem, generous padding. Page heading, then a wide paper card (or a quiet KPI row + one card).
4. **Parent** — top wordmark + text tabs (underline/wash, not boxed); bottom tabs on small screens, same language.

Nested cards are wrong. A card contains lists, tables, and rows — it does not contain more cards.

## 8. Intensity

**Flat paper (default):** staff dashboards, tables, mark entry, attendance, fees, settings, parent portal chrome.

**Neo-brutalist (touches):** primary CTAs, badges, empty states, login / 2FA / signup / link-student, modals.

## 9. Accessibility

- Body text ≥ 4.5:1 on paper / paper-card.
- `--color-warning` is fill + ink text, never text-on-cream.
- Focus outline sits outside any hard shadow.
- Status is color + label.

## 10. Brand assets (Kowe)

Source of truth: `kowe_brand_assets/kowe-logo-kit/` (see `KOWE-logo-guidelines.md`). Runtime copies live in each app’s `public/` (`favicon*` / icons at root; lockups under `public/brand/`).

| Surface | Asset | Component |
|---|---|---|
| Auth / onboarding / portal home | `kowe-horizontal.svg` (≥96 px wide) | `KoweLockup` |
| Staff sidebar, parent/platform chrome | `kowe-symbol.svg` (≥24 px); `kowe-symbol-small.svg` under 24 px | `KoweMark` |
| Browser / PWA | `web/` favicons + `site.webmanifest` | Next `metadata.icons` |

- Clear space: ½ tile height around every lockup.
- Never retype the wordmark in a UI font; Operate chrome is **symbol + school/platform label only**.
- Don’t place full-colour logo on Coral; don’t stretch or recolour outside the palette.

## 11. Pencil marks

Borrowed from a pencil-on-paper study, then held to this system. These are interior marks on the flat sheet. They do not add a font, a palette, a shadow, or a new shell.

**Guideline.** Outer frames stay hairline ink. Inside a sheet, table body rows use `--color-rule`. Card headers use the dashed perforation. Header cells keep the 1.5px ink rule.

**One coral margin.** A single working sheet per view — the attendance register, or the collections ledger when that ledger is the page's sheet — carries an interior vertical rule: 1.5px `--color-accent-2` at 45% opacity, 2rem from the left edge (3rem from `sm` up). Text sits to its right. KPI tiles, the sidebar, and a second table on the same view do not get a margin.

**Mono stamps.** KPI labels and badge text are JetBrains Mono, 11px, uppercase, tracking `0.06em`. The KPI value stays Space Grotesk. Badges keep the ink border and hard shadow. The fill is a pencil wash of the status hue (green, yellow, red, indigo) with ink text. Solid fill stays on primary buttons.

**Paper field.** The page background is cream, ruled with a 1px `--color-rule` line every 24px, plus a fixed fiber noise at low opacity. Sidebar, top bar, and cards are opaque, so the ruling shows in the margins. Cards use `--color-paper-card`. Table headers use `--color-kraft`. Inputs use `--color-paper-field`.

**Status numerals.** Outstanding and overdue values use `--color-accent-2-ink`. Collected, present, and paid values use `--color-success-ink`. Every other figure stays ink. The label still names the metric.

**Rate bar.** Where the API already returns a rate (collection rate, attendance rate), the tile draws one flat hatch bar in that hue. The percentage text stays ink. No bar stands in for a count.

**One aside.** When the loaded data names a real pending fact (outstanding fees, unmarked classes, days absent), the page shows one line in italic Kalam, ink on `--color-paper-card`, with a 3px coral left rule. No tape, no second aside on the same view. Empty states keep their own Kalam line.

**A mark, only with a series.** A KPI draws a dotted ink stroke, last point in coral, only when the API returns a trend. One attendance chart may use a 45° graphite hatch on flat paper; the peak bar is coral. No chart stands in for a number that has no series. The chart card has no offset shadow.

## 12. Dark theme — "ink sheet"

Taken from the waitlist card: the charcoal ink becomes the desk and cream becomes the ink. Same system, same intensity dial, same fonts and radii; only the stock flips. Hairlines, text and hard offset shadows turn cream, so a primary button reads as an indigo block with a cream shadow.

**Switching.** `data-theme="light" | "dark"` on `<html>`, set by an inline script in `<head>` before first paint (`lib/theme.ts`). The choice is Light / Dark / Auto, stored per browser under `kowe-theme`; Auto (the default) follows the device live. The switch (`ThemeSwitch`) sits in the staff sidebar footer, the platform header, and an Appearance card on the staff profile and parent account pages. Use the `dark:` variant for the few places a token can't carry it.

| Token | Light | Dark |
|---|---|---|
| `--color-ink` | `#211F26` | `#F4EEE2` |
| `--color-paper` | `#FBF6EC` | `#211F26` |
| `--color-paper-tint` | `#F3EBDA` | `#312D38` |
| `--color-paper-card` | `#F7F1E4` | `#29262F` |
| `--color-kraft` | `#EAE3D2` | `#36323E` |
| `--color-paper-field` | `#FFFDF9` | `#1B1A20` |
| `--color-rule` | `#D8D2C5` | `#4A4553` |
| `--color-accent-1` | `#5B3DE8` | `#5B3DE8` (fill never changes) |
| `--color-accent-1-ink` | `#5B3DE8` | `#B4A6FF` (4.5:1 on every dark wash) |
| `--color-accent-2-ink` | `#9A4030` | `#FF9B73` |
| `--color-success` / `-ink` | `#1C9C7C` / `#0E6E54` | `#2BB592` / `#62D6B1` |
| `--color-danger` / `-ink` | `#E14B4B` / `#8B2424` | `#E85656` / `#FF8F8F` |
| `--color-ink-soft` | `#211F26` (= ink) | ink 45% over paper |
| `--color-danger-fill` | `#8B2424` | `#C0392B` (destructive button, cream text 5.05:1) |
| `--color-cream` | `#FBF6EC` | `#FBF6EC` (fixed) |
| `--color-charcoal` | `#211F26` | `#211F26` (fixed) |

Rules:

- **Indigo as text is `accent-1-ink`.** `text-`, `outline-` and focus rings use `accent-1-ink`; `#5B3DE8` as text is only 2:1 on charcoal. `bg-accent-1` stays the brand indigo.
- **Text on a fixed fill uses a fixed colour.** `bg-accent-1 text-cream`, `bg-warning text-charcoal`. `text-paper-card` belongs only on `bg-ink` and the `-ink` fills, which flip together.
- **Inverted button** (cream fill on dark) takes an indigo offset shadow, like the waitlist chips; every other shadow stays ink (cream).
- **Scrims** are `bg-charcoal/40–50`, `bg-black/60` on dark. Never `bg-ink/…` for a backdrop: on dark that's a cream wash.
- **Logo.** `KoweMark` and `KoweLockup` swap to the reversed kit files (cream tile, indigo ring, cream wordmark) on dark.
- **Paper stays paper.** Anything that ends up printed previews on `bg-cream` with charcoal text in both themes: the school logo and signature wells on `/admin/school` today. Printing always uses the light tokens (`@media print` in `globals.css`), because browsers drop backgrounds and dark tokens would print cream on white.
- **Indigo fills on charcoal.** Native checkboxes take `accent-accent-1 dark:accent-accent-1-ink`; a progress fill that sits on kraft uses `dark:bg-accent-1-ink` inside an `border-ink/50` track. Brand indigo on charcoal is only 2.3:1.
- **The dial stays down in dense data.** A cream mark on charcoal reads louder than a charcoal one on cream, so badges take a `var(--color-ink-soft)` shadow and pencil-bar hatching uses `ink-soft`. Identical to ink in light; stepped down on dark. Buttons, cards and modals keep the full cream shadow.
- **Opacity floors.** Text or glyphs that carry information (an empty-cell "—", an unmarked day, an add "+") are at least `ink/55`. Tile and chip outlines at `border-ink/25` add `dark:border-ink/40`. Table row hover is `ink/[0.04]`, `ink/[0.08]` on dark.
- **Paper field.** The 24px ruling stays, at 55% rule strength; the grain drops to 6% opacity. `color-scheme` follows the theme so native checkboxes, dates and scrollbars match.

---

## Tailwind (`src/app/globals.css`)

Tokens live in `@theme`. Keep the root `globals.css` copy in sync.

## Fonts (`src/app/layout.tsx`)

Space Grotesk, Inter, JetBrains Mono, Kalam as `--font-heading`, `--font-body`, `--font-mono`, `--font-accent` on `<body>`.
