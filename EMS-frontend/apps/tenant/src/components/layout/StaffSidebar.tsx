"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Badge, Button } from "@/components/ui";
import { cn } from "@/lib/cn";
import { confirmDiscard } from "@/lib/unsaved-changes";
import {
  STAFF_NAV,
  STAFF_NAV_COLLAPSIBLE,
  STAFF_NAV_SECTIONS,
  isStaffRole,
  type StaffNavItem,
} from "@/lib/mocks/staff-nav";
import { useAppSession } from "@/lib/auth/use-app-session";
import { useSchoolSetup } from "@/components/setup/use-school-setup";
import { KoweMark } from "./KoweMark";
import { ThemeSwitch } from "@/components/ui/theme-switch";
import { StaffNavIcon } from "./StaffNavIcon";

function isNavActive(pathname: string, href: string, items: StaffNavItem[]) {
  if (pathname === href) return true;
  if (href === items[0]?.href) return false;
  const longerChildMatches = items.some(
    (item) =>
      item.href !== href &&
      item.href.length > href.length &&
      item.href.startsWith(`${href}/`) &&
      (pathname === item.href || pathname.startsWith(`${item.href}/`)),
  );
  if (longerChildMatches) return false;
  return pathname.startsWith(`${href}/`);
}

const FOCUS =
  "focus-visible:outline focus-visible:outline-[3px] focus-visible:outline-offset-[-3px] focus-visible:outline-accent-1-ink";

/** Section labels share the mono stamp voice used on badges and KPI labels. */
const SECTION_LABEL =
  "text-[11px] font-medium uppercase tracking-[0.06em] text-ink/70";

function NavLink({
  item,
  active,
  onNavigate,
}: {
  item: StaffNavItem;
  active: boolean;
  onNavigate?: () => void;
}) {
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      className={cn(
        "relative flex items-center gap-3 rounded-[var(--radius-nb-sm)] px-3 py-2 text-sm transition-colors",
        FOCUS,
        active
          ? "bg-paper-tint font-semibold text-ink"
          : "font-medium text-ink/70 hover:bg-paper-tint/60 hover:text-ink",
      )}
      style={{ fontFamily: "var(--font-heading)" }}
      aria-current={active ? "page" : undefined}
    >
      {active ? (
        <span className="absolute inset-y-1.5 left-0 w-[3px] rounded-r-sm bg-ink" aria-hidden />
      ) : null}
      <StaffNavIcon href={item.href} className="shrink-0 opacity-80" />
      {item.label}
    </Link>
  );
}

function Chevron({ open }: { open: boolean }) {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden
      className={cn("shrink-0 motion-safe:transition-transform motion-safe:duration-150", open ? "rotate-90" : "")}
    >
      <path d="M9 6l6 6-6 6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

const ROLE_BADGE_LABEL: Record<string, string> = {
  admin: "Admin",
  teacher: "Teacher",
  bursar: "Bursar",
};

type StaffSidebarProps = {
  onNavigate?: () => void;
  className?: string;
};

export function StaffSidebar({ onNavigate, className }: StaffSidebarProps) {
  const pathname = usePathname();
  const { role, displayName, schoolName, logout } = useAppSession();
  const storageKey = `kowe.staffNav.open.${role ?? "none"}`;
  // Which sections are open, by id. Unset means "open only if it holds the
  // current page". Read after mount so the server render matches.
  const [openSections, setOpenSections] = useState<Record<string, boolean>>({});
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(storageKey);
      setOpenSections(saved ? (JSON.parse(saved) as Record<string, boolean>) : {});
    } catch {
      setOpenSections({});
    }
  }, [storageKey]);

  const staffRole = isStaffRole(role) ? role : null;
  const items = staffRole ? STAFF_NAV[staffRole] : [];
  // The setup checklist link shows until the school's setup is known to be
  // finished. Showing it while loading keeps the nav from shifting during
  // onboarding; a finished school sees it drop out once.
  const setup = useSchoolSetup(staffRole === "admin");
  const showSetup = staffRole === "admin" && !setup.data?.completed_at && !setup.isError;
  const sections = (staffRole ? STAFF_NAV_SECTIONS[staffRole] : []).map((section) => ({
    ...section,
    items: section.items.filter((item) => item.href !== "/admin/setup" || showSetup),
  }));
  const collapsible = staffRole ? STAFF_NAV_COLLAPSIBLE[staffRole] : false;
  const activeSectionId = sections.find((section) =>
    section.items.some((item) => isNavActive(pathname, item.href, items)),
  )?.id;

  // Arriving on a page reopens its section, even one the user folded earlier.
  useEffect(() => {
    if (!activeSectionId) return;
    setOpenSections((current) =>
      current[activeSectionId] === false ? { ...current, [activeSectionId]: true } : current,
    );
  }, [activeSectionId]);

  if (!staffRole) {
    return null;
  }

  function isOpen(id: string) {
    return openSections[id] ?? id === activeSectionId;
  }

  function toggle(id: string) {
    setOpenSections((current) => {
      const next = { ...current, [id]: !isOpen(id) };
      try {
        window.localStorage.setItem(storageKey, JSON.stringify(next));
      } catch {
        // Private mode or full storage: the choice just won't be remembered.
      }
      return next;
    });
  }

  function handleLogout() {
    confirmDiscard(() => void logout());
  }

  return (
    <aside
      className={cn(
        "flex h-full w-[248px] flex-col border-r border-ink/20 bg-paper",
        className,
      )}
    >
      <div className="px-5 py-6">
        <div className="flex items-center gap-3">
          <KoweMark size={32} />
          <div className="min-w-0">
            <p className="truncate text-sm font-medium text-ink/80">{schoolName}</p>
          </div>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 pb-4" aria-label="Staff">
        {sections.map((section) => {
          const links = section.items.map((item) => (
            <li key={item.href}>
              <NavLink item={item} active={isNavActive(pathname, item.href, items)} onNavigate={onNavigate} />
            </li>
          ));
          if (!section.label) {
            return (
              <ul key={section.id} className="space-y-0.5">
                {links}
              </ul>
            );
          }
          const headingId = `staff-nav-${section.id}`;
          if (!collapsible) {
            return (
              <section key={section.id} className="mt-5" aria-labelledby={headingId}>
                <h2 id={headingId} className={cn("px-3 pb-1.5", SECTION_LABEL)} style={{ fontFamily: "var(--font-mono)" }}>
                  {section.label}
                </h2>
                <ul className="space-y-0.5">{links}</ul>
              </section>
            );
          }
          const open = isOpen(section.id);
          const listId = `${headingId}-links`;
          const holdsActive = section.id === activeSectionId;
          return (
            <section key={section.id} className="mt-2 first-of-type:mt-4">
              <h2>
                <button
                  type="button"
                  aria-expanded={open}
                  aria-controls={listId}
                  onClick={() => toggle(section.id)}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-[var(--radius-nb-sm)] px-3 py-2 text-left hover:bg-paper-tint/60 hover:text-ink",
                    FOCUS,
                    SECTION_LABEL,
                  )}
                  style={{ fontFamily: "var(--font-mono)" }}
                >
                  <span className="flex-1">{section.label}</span>
                  {holdsActive && !open ? (
                    <span className="size-1.5 rounded-full bg-ink" title="The page you're on is in here" aria-hidden />
                  ) : null}
                  <Chevron open={open} />
                </button>
              </h2>
              <ul id={listId} hidden={!open} className="space-y-0.5 pb-1">
                {links}
              </ul>
            </section>
          );
        })}
      </nav>

      <div className="mt-auto border-t border-ink/15 px-4 py-4">
        <Link
          href="/profile"
          className="block truncate text-sm font-semibold underline-offset-2 hover:underline"
          style={{ fontFamily: "var(--font-heading)" }}
          title="Your profile"
        >
          {displayName}
        </Link>
        <div className="mt-2 flex items-center justify-between gap-2">
          <Badge variant="default">{ROLE_BADGE_LABEL[staffRole] ?? staffRole}</Badge>
          <Link href="/profile" className="text-xs font-medium text-ink/70 underline">
            Profile
          </Link>
        </div>
        <ThemeSwitch className="mt-3" />
        <Button
          variant="ghost"
          size="sm"
          className="mt-3 w-full"
          onClick={handleLogout}
        >
          Log out
        </Button>
      </div>
    </aside>
  );
}
