"use client";

import { useId, useSyncExternalStore } from "react";
import { cn } from "@/lib/cn";
import {
  THEME_CHANGE_EVENT,
  THEME_STORAGE_KEY,
  applyThemeChoice,
  readThemeChoice,
  type ThemeChoice,
} from "@/lib/theme";

const OPTIONS: { value: ThemeChoice; label: string }[] = [
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
  { value: "system", label: "Auto" },
];

function subscribe(onChange: () => void) {
  const onStorage = (e: StorageEvent) => {
    if (e.key === THEME_STORAGE_KEY) onChange();
  };
  window.addEventListener(THEME_CHANGE_EVENT, onChange);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(THEME_CHANGE_EVENT, onChange);
    window.removeEventListener("storage", onStorage);
  };
}

/**
 * Light / Dark / Auto, as three stamped segments. Auto follows the device.
 * Native radios underneath, so arrow keys move between the three.
 */
export function ThemeSwitch({ className }: { className?: string }) {
  const name = useId();
  const choice = useSyncExternalStore(subscribe, readThemeChoice, () => "system" as ThemeChoice);

  return (
    <fieldset className={cn("min-w-0", className)}>
      <legend className="sr-only">Theme</legend>
      <div className="grid grid-cols-3 overflow-hidden rounded-[var(--radius-nb-sm)] border border-ink/40">
        {OPTIONS.map((opt) => {
          const checked = choice === opt.value;
          return (
            <label
              key={opt.value}
              className={cn(
                "relative flex min-h-9 cursor-pointer items-center justify-center px-2 font-mono text-[11px] uppercase tracking-[0.06em] [&:not(:first-child)]:border-l [&:not(:first-child)]:border-ink/40",
                "has-[:focus-visible]:outline has-[:focus-visible]:outline-[3px] has-[:focus-visible]:-outline-offset-[3px] has-[:focus-visible]:outline-accent-1-ink",
                checked ? "bg-ink font-bold text-paper" : "text-ink/75 hover:bg-paper-tint hover:text-ink",
              )}
            >
              <input
                type="radio"
                name={name}
                value={opt.value}
                checked={checked}
                onChange={() => applyThemeChoice(opt.value)}
                className="sr-only"
              />
              {opt.label}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
