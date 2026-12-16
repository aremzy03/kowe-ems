/**
 * Light / dark theme. The choice ("light", "dark" or "system") is kept per
 * browser in localStorage; what the page shows is `data-theme` on <html>,
 * always "light" or "dark", which globals.css keys the dark tokens off.
 *
 * THEME_SCRIPT runs inline in <head> before first paint, so a dark device
 * never flashes cream. It also follows the device live while the choice is
 * "system", on every page, switch mounted or not.
 */

export type ThemeChoice = "light" | "dark" | "system";

export const THEME_STORAGE_KEY = "kowe-theme";
export const THEME_CHANGE_EVENT = "kowe-theme-change";

export const THEME_SCRIPT = `(function(){
var k=${JSON.stringify(THEME_STORAGE_KEY)},d=document.documentElement,m=window.matchMedia("(prefers-color-scheme: dark)");
function c(){try{var v=localStorage.getItem(k);return v==="light"||v==="dark"?v:"system"}catch(e){return "system"}}
function a(){var v=c();d.dataset.theme=v==="system"?(m.matches?"dark":"light"):v}
a();
m.addEventListener("change",function(){if(c()==="system")a()});
window.addEventListener("storage",function(e){if(e.key===k)a()});
})();`;

export function readThemeChoice(): ThemeChoice {
  try {
    const v = window.localStorage.getItem(THEME_STORAGE_KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

export function applyThemeChoice(choice: ThemeChoice) {
  try {
    if (choice === "system") window.localStorage.removeItem(THEME_STORAGE_KEY);
    else window.localStorage.setItem(THEME_STORAGE_KEY, choice);
  } catch {
    // Private mode or full storage: the choice holds for this page only.
  }
  const dark =
    choice === "dark" ||
    (choice === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  window.dispatchEvent(new Event(THEME_CHANGE_EVENT));
}
