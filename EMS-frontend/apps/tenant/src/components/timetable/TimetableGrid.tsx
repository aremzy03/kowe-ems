"use client";

import { cn } from "@/lib/cn";
import type { TimetableCell, TimetableGrid as Grid } from "@/lib/api/timetable";

/**
 * Weekday × period grid for one class (item 14). Read-only unless
 * `onPick` is given. Break rows span the week. `today` highlights a column.
 */
export function TimetableGrid({
  grid,
  today,
  onPick,
  compact = false,
}: {
  grid: Grid;
  today?: number | null;
  onPick?: (weekday: number, periodId: string, cell: TimetableCell | undefined) => void;
  compact?: boolean;
}) {
  const cells = new Map(grid.cells.map((c) => [`${c.weekday}:${c.period}`, c]));
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] table-fixed border-collapse text-sm">
        <thead>
          <tr>
            <th className="w-24 border-b-2 border-ink px-2 py-2 text-left text-xs font-semibold text-ink/70">Time</th>
            {grid.days.map((d) => (
              <th
                key={d.n}
                scope="col"
                className={cn(
                  "border-b-2 border-ink px-2 py-2 text-left font-semibold",
                  today === d.n && "bg-wash-info",
                )}
                style={{ fontFamily: "var(--font-heading)" }}
              >
                {d.name}
                {today === d.n ? <span className="ml-1 text-xs font-normal text-ink/65">today</span> : null}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {grid.periods.map((p) =>
            p.kind === "break" ? (
              <tr key={p.id} className="bg-paper-tint/70">
                <th scope="row" className="border-b border-ink/15 px-2 py-1 text-left text-xs font-normal text-ink/65">
                  <span className="font-semibold text-ink/80">{p.label}</span>
                  <span className="block" style={{ fontFamily: "var(--font-mono)" }}>
                    {p.start}–{p.end}
                  </span>
                </th>
                <td colSpan={grid.days.length} className="border-b border-ink/15 px-2 py-1 text-center text-xs uppercase tracking-wider text-ink/55">
                  {p.label}
                </td>
              </tr>
            ) : (
              <tr key={p.id}>
                <th scope="row" className="border-b border-ink/15 px-2 py-1.5 text-left align-top text-xs font-normal text-ink/65">
                  <span className="font-semibold text-ink/80">{p.label}</span>
                  <span className="block" style={{ fontFamily: "var(--font-mono)" }}>
                    {p.start}–{p.end}
                  </span>
                </th>
                {grid.days.map((d) => {
                  const cell = cells.get(`${d.n}:${p.id}`);
                  const body = cell ? (
                    <>
                      <span className="block truncate font-semibold">{compact ? cell.subject_code || cell.subject_name : cell.subject_name}</span>
                      <span className="block truncate text-xs text-ink/65">{cell.teacher_name || "No teacher"}</span>
                    </>
                  ) : onPick ? (
                    <span className="text-xs text-ink/35">+</span>
                  ) : null;
                  const tone = cell?.clash
                    ? "border-danger bg-wash-danger"
                    : cell
                      ? "border-ink/25 bg-paper-card"
                      : "border-dashed border-ink/20";
                  return (
                    <td key={d.n} className={cn("border-b border-ink/15 p-1 align-top", today === d.n && "bg-wash-info/40")}>
                      {onPick ? (
                        <button
                          type="button"
                          title={cell?.clash ?? undefined}
                          aria-label={`${d.name} ${p.label}: ${cell ? `${cell.subject_name}, ${cell.teacher_name}` : "empty"}`}
                          className={cn(
                            "h-full min-h-[3rem] w-full rounded-[var(--radius-nb-sm)] border px-2 py-1 text-left hover:border-ink",
                            tone,
                          )}
                          onClick={() => onPick(d.n, p.id, cell)}
                        >
                          {body}
                        </button>
                      ) : (
                        <div className={cn("min-h-[3rem] rounded-[var(--radius-nb-sm)] border px-2 py-1", cell ? tone : "border-transparent")}>
                          {body}
                        </div>
                      )}
                    </td>
                  );
                })}
              </tr>
            ),
          )}
        </tbody>
      </table>
    </div>
  );
}
