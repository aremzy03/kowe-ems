import { Label, Select } from "@/components/ui";
import type { Term } from "@/lib/api/academics";
import { termLabel, termsInOrder } from "@/lib/terms";

/** Newest term first, the current one marked. */
export function TermSelect({
  id,
  terms,
  value,
  onChange,
}: {
  id: string;
  terms: readonly Term[];
  value: string;
  onChange: (term: string) => void;
}) {
  return (
    <div className="sm:min-w-68">
      <Label htmlFor={id}>Term</Label>
      <Select id={id} value={value} onChange={(event) => onChange(event.target.value)} className="min-h-11">
        {termsInOrder(terms)
          .reverse()
          .map((term) => (
            <option key={term.id} value={term.id}>
              {termLabel(term)}
              {term.is_active ? " (current)" : ""}
            </option>
          ))}
      </Select>
    </div>
  );
}
