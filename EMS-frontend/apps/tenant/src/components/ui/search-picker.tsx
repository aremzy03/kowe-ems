"use client";

import { useMemo } from "react";
import { EntitySearchField, type EntitySearchOption } from "./entity-search-field";

export type SearchPickerOption = EntitySearchOption;

/**
 * Type-to-search replacement for a dropdown whose list can grow long:
 * classes, subjects, teaching assignments, people. Filters the given
 * options as you type and shows the first matches.
 *
 * ``allLabel`` makes it a filter: an "All …" choice (value "") sits at the
 * top of the list and shows while nothing narrower is picked.
 */
export function SearchPicker({
  id,
  value,
  onChange,
  options,
  allLabel,
  placeholder = "Type to search",
  emptyMessage = "No matches. Check the spelling.",
  disabled,
  loading,
  className,
  maxResults = 10,
  describedBy,
  ariaLabel,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
  options: SearchPickerOption[];
  /** For filters: the label of the empty value, e.g. "All classes". */
  allLabel?: string;
  placeholder?: string;
  emptyMessage?: string;
  disabled?: boolean;
  loading?: boolean;
  className?: string;
  maxResults?: number;
  describedBy?: string;
  ariaLabel?: string;
}) {
  const list = useMemo(
    () => (allLabel ? [{ id: "", label: allLabel }, ...options] : options),
    [allLabel, options],
  );
  return (
    <EntitySearchField
      id={id}
      value={value}
      onChange={onChange}
      options={list}
      placeholder={loading ? "Loading…" : placeholder}
      emptyMessage={emptyMessage}
      disabled={disabled}
      loading={loading}
      className={className}
      debounceMs={0}
      maxResults={maxResults}
      allowClear={false}
      describedBy={describedBy}
      ariaLabel={ariaLabel}
    />
  );
}
