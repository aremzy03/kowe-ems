"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, Label } from "@/components/ui";
import { Modal } from "@/components/ui/client";
import { academicsApi, type Subject, type SubjectBulkResult } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { cn } from "@/lib/cn";

type Row = { code: string; name: string };
type Section = "primary" | "jss" | "ss";

/** The national curriculum's usual subjects per section. Schools untick or edit afterwards. */
const STANDARD: { key: Section; label: string; subjects: Row[] }[] = [
  {
    key: "primary",
    label: "Primary",
    subjects: [
      { code: "ENG", name: "English Language" },
      { code: "MTH", name: "Mathematics" },
      { code: "BST", name: "Basic Science and Technology" },
      { code: "NVE", name: "National Values Education" },
      { code: "CCA", name: "Cultural and Creative Arts" },
      { code: "PVS", name: "Pre-Vocational Studies" },
      { code: "PHE", name: "Physical and Health Education" },
      { code: "CRS", name: "Christian Religious Studies" },
      { code: "IRS", name: "Islamic Religious Studies" },
      { code: "FRE", name: "French" },
    ],
  },
  {
    key: "jss",
    label: "Junior secondary",
    subjects: [
      { code: "ENG", name: "English Language" },
      { code: "MTH", name: "Mathematics" },
      { code: "BSC", name: "Basic Science" },
      { code: "BTE", name: "Basic Technology" },
      { code: "SOS", name: "Social Studies" },
      { code: "CIV", name: "Civic Education" },
      { code: "CCA", name: "Cultural and Creative Arts" },
      { code: "PHE", name: "Physical and Health Education" },
      { code: "BUS", name: "Business Studies" },
      { code: "AGR", name: "Agricultural Science" },
      { code: "HEC", name: "Home Economics" },
      { code: "COM", name: "Computer Studies" },
      { code: "CRS", name: "Christian Religious Studies" },
      { code: "IRS", name: "Islamic Religious Studies" },
      { code: "FRE", name: "French" },
    ],
  },
  {
    key: "ss",
    label: "Senior secondary",
    subjects: [
      { code: "ENG", name: "English Language" },
      { code: "MTH", name: "Mathematics" },
      { code: "BIO", name: "Biology" },
      { code: "CHE", name: "Chemistry" },
      { code: "PHY", name: "Physics" },
      { code: "FMT", name: "Further Mathematics" },
      { code: "AGR", name: "Agricultural Science" },
      { code: "GEO", name: "Geography" },
      { code: "ECO", name: "Economics" },
      { code: "GOV", name: "Government" },
      { code: "LIT", name: "Literature in English" },
      { code: "CIV", name: "Civic Education" },
      { code: "ACC", name: "Financial Accounting" },
      { code: "CMR", name: "Commerce" },
      { code: "TDR", name: "Technical Drawing" },
      { code: "COM", name: "Computer Studies" },
      { code: "CRS", name: "Christian Religious Studies" },
      { code: "IRS", name: "Islamic Religious Studies" },
    ],
  },
];

const CHECKBOX = "h-4 w-4 shrink-0 accent-[var(--color-accent-1)]";
const LINE = /^\s*([A-Za-z0-9]{1,20})\s*(?:[,\t;:|]|\s[-–]\s)\s*(.+?)\s*$/;

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

function nameKey(name: string) {
  return name.trim().replace(/\s+/g, " ").toLowerCase();
}

/** "MTH, Mathematics", "MTH - Mathematics" or two cells copied from a spreadsheet. */
function parsePasted(text: string): { rows: Row[]; problems: string[] } {
  const rows: Row[] = [];
  const problems: string[] = [];
  text.split(/\r?\n/).forEach((line, index) => {
    if (!line.trim()) return;
    const match = LINE.exec(line);
    if (!match) {
      problems.push(`Line ${index + 1}: put the code first, then a comma, then the name.`);
      return;
    }
    rows.push({ code: match[1].toUpperCase(), name: match[2].replace(/\s+/g, " ") });
  });
  return { rows, problems };
}

function unique(rows: Row[]): Row[] {
  const seen = new Set<string>();
  return rows.filter((row) => {
    if (seen.has(row.code)) return false;
    seen.add(row.code);
    return true;
  });
}

export function bulkMessage(result: SubjectBulkResult) {
  const added = result.created.length;
  const kept = result.skipped.length;
  if (!added) return kept ? "All of those subjects are already here. Nothing was added." : "Nothing was added.";
  return `Added ${plural(added, "subject")}.${kept ? ` ${kept} already existed and were left alone.` : ""}`;
}

function SubjectBulkForm({
  existing,
  onDone,
  onCancel,
}: {
  existing: Subject[];
  onDone: (message: string) => void;
  onCancel?: () => void;
}) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<"standard" | "paste">("standard");
  const [sections, setSections] = useState<Section[]>([]);
  const [pasted, setPasted] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [conflicts, setConflicts] = useState<{ message: string; lines: string[] } | null>(null);

  const byCode = new Map(existing.map((s) => [(s.code ?? "").toUpperCase(), s]));
  const names = new Set(existing.map((s) => nameKey(s.name)));
  /** new: will be added · have: already here · clash: its code belongs to another subject. */
  const statusOf = (row: Row): "new" | "have" | "clash" => {
    const owner = byCode.get(row.code);
    if (owner) return nameKey(owner.name) === nameKey(row.name) ? "have" : "clash";
    return names.has(nameKey(row.name)) ? "have" : "new";
  };
  const isNew = (row: Row) => statusOf(row) === "new";

  const parsed = parsePasted(pasted);
  const rows =
    mode === "standard"
      ? unique(STANDARD.filter((g) => sections.includes(g.key)).flatMap((g) => g.subjects))
      : unique(parsed.rows);
  const fresh = rows.filter(isNew);
  const clashes = rows.filter((row) => statusOf(row) === "clash");
  const blocked = mode === "paste" && parsed.problems.length > 0;

  const apply = useMutation({
    mutationFn: () => academicsApi.subjects.bulk(fresh),
    onMutate: () => setError(null),
    onSuccess: (result) => {
      void qc.invalidateQueries({ queryKey: ["academics"] });
      setSections([]);
      setPasted("");
      if (result.conflicts.length) {
        // Keep the form open: a clash needs the admin to choose a different code.
        setConflicts({ message: bulkMessage(result), lines: result.conflicts });
        return;
      }
      onDone(bulkMessage(result));
    },
    onError: (err) => setError(formatApiError(err, "Could not add the subjects. Try again.")),
  });

  if (conflicts) {
    return (
      <div className="space-y-3">
        <p className="text-sm font-medium" role="status">
          {conflicts.message}
        </p>
        <div role="alert" className="space-y-1 rounded-[var(--radius-nb-sm)] border border-ink bg-wash-warning px-3 py-2 text-sm">
          <p className="font-semibold">Some codes are already taken</p>
          <ul className="list-disc space-y-1 pl-5">
            {conflicts.lines.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p>Add those subjects one at a time with a different code, or rename the existing one.</p>
        </div>
        <Button
          size="sm"
          className="min-h-11"
          onClick={() => {
            const message = conflicts.message;
            setConflicts(null);
            onDone(message);
          }}
        >
          Done
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div role="radiogroup" aria-label="How to add subjects" className="flex flex-wrap gap-2">
        {(
          [
            ["standard", "Standard subjects"],
            ["paste", "Paste a list"],
          ] as const
        ).map(([key, label]) => (
          <label
            key={key}
            className={cn(
              "flex min-h-11 cursor-pointer items-center gap-2 rounded-[var(--radius-nb-sm)] border px-3 text-sm font-semibold",
              mode === key ? "border-ink bg-paper-card shadow-nb-sm" : "border-rule text-ink/75",
            )}
          >
            <input
              type="radio"
              name="subject-bulk-mode"
              className={CHECKBOX}
              checked={mode === key}
              onChange={() => setMode(key)}
            />
            {label}
          </label>
        ))}
      </div>

      {mode === "standard" ? (
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">Sections your school teaches</legend>
          <div className="grid gap-2 sm:grid-cols-3">
            {STANDARD.map((group) => (
              <label
                key={group.key}
                className="flex items-start gap-3 rounded-[var(--radius-nb-sm)] border border-ink bg-paper-card px-3 py-2 has-[:checked]:bg-wash-info"
              >
                <input
                  type="checkbox"
                  className={`${CHECKBOX} mt-0.5`}
                  checked={sections.includes(group.key)}
                  onChange={() =>
                    setSections(
                      sections.includes(group.key)
                        ? sections.filter((s) => s !== group.key)
                        : [...sections, group.key],
                    )
                  }
                />
                <span>
                  <span className="block text-sm font-semibold">{group.label}</span>
                  <span className="block text-xs text-ink/70">{plural(group.subjects.length, "subject")}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      ) : (
        <div>
          <Label htmlFor="subject-bulk-paste">Subjects, one per line</Label>
          <textarea
            id="subject-bulk-paste"
            className="mt-1 block min-h-40 w-full rounded-[var(--radius-nb-sm)] border-2 border-ink bg-paper-field px-3 py-2 font-mono text-sm"
            value={pasted}
            onChange={(event) => setPasted(event.target.value)}
            placeholder={"MTH, Mathematics\nENG, English Language"}
            aria-describedby="subject-bulk-paste-help"
            aria-invalid={blocked || undefined}
          />
          <p id="subject-bulk-paste-help" className="mt-1.5 text-xs text-ink/70">
            The code, a comma, then the name. Two columns copied from a spreadsheet work too.
          </p>
          {blocked ? (
            <ul role="alert" className="mt-2 space-y-1 text-sm font-medium text-danger-ink">
              {parsed.problems.slice(0, 5).map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          ) : null}
        </div>
      )}

      {rows.length ? (
        <div className="space-y-1">
          <p className="text-sm font-semibold">
            {fresh.length
              ? `${plural(fresh.length, "new subject")} will be added`
              : clashes.length
                ? "Nothing new can be added"
                : "All of these are already here"}
          </p>
          <ul className="flex max-h-40 flex-wrap gap-1.5 overflow-y-auto">
            {rows.map((row) => {
              const status = statusOf(row);
              return (
                <li
                  key={row.code}
                  className={cn(
                    "rounded-[var(--radius-nb-sm)] border px-2 py-0.5 text-xs",
                    status === "new" && "border-ink bg-paper-card",
                    status === "have" && "border-rule text-ink/70",
                    status === "clash" && "border-dashed border-danger-ink text-danger-ink",
                  )}
                >
                  <span className="font-mono">{row.code}</span> {row.name}
                  {status === "have" ? <span className="sr-only"> (already added)</span> : null}
                  {status === "clash" ? <span className="sr-only"> (code already used)</span> : null}
                </li>
              );
            })}
          </ul>
          {clashes.length ? (
            <p className="text-sm text-danger-ink">
              {clashes
                .map((row) => `${row.code} is already used by ${byCode.get(row.code)?.name}`)
                .join(". ")}
              . {clashes.length === 1 ? "It is" : "They are"} skipped. If it&apos;s the same subject under
              another name, there&apos;s nothing to do; if not, add it on its own with a different code.
            </p>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          className="min-h-11"
          onClick={() => apply.mutate()}
          disabled={!fresh.length || blocked || apply.isPending}
        >
          {apply.isPending
            ? "Adding…"
            : !rows.length
              ? mode === "standard"
                ? "Choose a section"
                : "Paste your subjects"
              : fresh.length
                ? `Add ${plural(fresh.length, "subject")}`
                : "Nothing new to add"}
        </Button>
        {onCancel ? (
          <Button size="sm" variant="ghost" className="min-h-11" onClick={onCancel}>
            Cancel
          </Button>
        ) : null}
      </div>
      <p className="text-xs text-ink/70">Subjects you already have are kept; only missing ones are added.</p>
    </div>
  );
}

/** Shown above the form when the school has no subjects yet. */
export function SubjectBulkPanel({ existing, onDone }: { existing: Subject[]; onDone: (message: string) => void }) {
  return (
    <div className="space-y-3 rounded-[var(--radius-nb)] border-[2.5px] border-ink bg-paper-card p-4 shadow-nb-sm">
      <div>
        <h3 className="font-heading text-base font-bold">Start with the standard subjects</h3>
        <p className="text-sm text-ink/70">
          Pick your sections and we&apos;ll add their usual subjects, or paste your own list. You can still add one at a time above.
        </p>
      </div>
      <SubjectBulkForm existing={existing} onDone={onDone} />
    </div>
  );
}

/** Smaller action once the school has subjects. */
export function SubjectBulkButton({ existing, onDone }: { existing: Subject[]; onDone: (message: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        Add many subjects
      </Button>
      <Modal open={open} onClose={() => setOpen(false)} title="Add many subjects" className="w-[min(100%-2rem,36rem)]">
        <SubjectBulkForm
          existing={existing}
          onCancel={() => setOpen(false)}
          onDone={(message) => {
            setOpen(false);
            onDone(message);
          }}
        />
      </Modal>
    </>
  );
}
