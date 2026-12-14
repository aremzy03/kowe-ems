/**
 * True when every word of `query` appears somewhere in `text`, so "Ada Okafor"
 * and "Okafor, Ada" find the same student. Mirrors the API's `config/search.py`.
 */
export function matchesSearch(text: string, query: string): boolean {
  const haystack = text.toLowerCase();
  return query
    .toLowerCase()
    .split(/[\s,]+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word));
}
