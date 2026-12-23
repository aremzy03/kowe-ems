---
version: 1
slug: "src-app-staff-admin-classes-id-page-tsx"
primary_target: "src/app/(staff)/admin/classes/[id]/page.tsx"
related_targets: ["src/app/(staff)/admin/classes/page.tsx"]
---

# Class page and Classes list

Mode: Operate. Audience: school admin. Job: see how one class is doing and which arm needs attention, without visiting four screens. View only; editing stays on Academics, Assignments, Attendance and Results.
Constraints: averages come from the last recompute; nothing computed reads "Not computed yet", never 0.

## Direction contract

- **THESIS:** Arms side by side on one sheet. Refuses the tabbed profile page that hides four facts behind four clicks.
- **OWN-WORLD:** Paper Brutalism at its quiet end: hairline cards, kraft table heads, mono numerals, one coral margin on the arms sheet.
- **STORY:** The admin sees the class's four figures, compares arms, finds the arm or subject lagging, and follows a link to the screen that fixes it.
- **FIRST VIEWPORT:** Class name with term and arm pickers at right, four figures in a row, then the arms sheet.
- **FORM:** Stacked sheets: arms, subjects, students. seed: none (pinned) "One page per class, covering all its arms ... Header, Key numbers, Arms table, Subjects table, Students"
- **FINISH:** "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
