"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Badge, Card, CardBody, type BadgeVariant } from "@/components/ui";
import { nextSetupStep, useSchoolSetup } from "@/components/setup/use-school-setup";
import {
  fetchAdminTodos,
  type AdminTodo,
  type AdminTodoSeverity,
} from "@/lib/api/academics";

const severity: Record<AdminTodoSeverity, { label: string; variant: BadgeVariant }> = {
  blocker: { label: "Needed", variant: "danger" },
  warning: { label: "Soon", variant: "warning" },
  info: { label: "Later", variant: "info" },
};

const MAX_ITEMS = 6;

/** To-dos that say the same thing as a setup step the setup card is showing as "Next". */
const SAME_AS_SETUP_STEP: Record<string, string[]> = {
  profile: ["school_profile_incomplete"],
};

/** The item list, unless the detail line already names every item. */
function listedItems(todo: AdminTodo): string[] {
  const detail = todo.detail.toLowerCase();
  return todo.items.every((item) => detail.includes(item.toLowerCase())) ? [] : todo.items;
}

function TodoRow({ todo }: { todo: AdminTodo }) {
  const { label, variant } = severity[todo.severity];
  const items = listedItems(todo);
  const shown = items.slice(0, MAX_ITEMS);
  const more = items.length - shown.length;
  return (
    <li className="flex flex-col gap-3 py-4 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={variant}>{label}</Badge>
          <span className="font-semibold">{todo.title}</span>
        </div>
        <p className="text-sm text-ink/70">{todo.detail}</p>
        {shown.length > 0 ? (
          <p className="text-sm">
            {shown.join(", ")}
            {more > 0 ? ` and ${more} more` : ""}
          </p>
        ) : null}
      </div>
      {/* 44px tall hit area; on wide rows the negative margin keeps it level with the title. */}
      <Link
        href={todo.href}
        className="-mx-2 inline-flex min-h-11 shrink-0 items-center gap-1 self-start whitespace-nowrap px-2 text-sm font-semibold text-accent-1-ink underline underline-offset-4 hover:no-underline sm:-my-3"
      >
        Fix this
        <span className="sr-only">: {todo.title}</span>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden className="shrink-0">
          <path
            d="M5 12h14M13 6l6 6-6 6"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </Link>
    </li>
  );
}

/** "Things to sort out this term" — hidden once everything is set up. */
export function AdminTodos() {
  const todos = useQuery({
    queryKey: ["academics", "admin-todos"],
    queryFn: fetchAdminTodos,
  });
  const setup = useSchoolSetup();
  const nextStep = nextSetupStep(setup.data);
  const shownBySetupCard = new Set(nextStep ? (SAME_AS_SETUP_STEP[nextStep.key] ?? []) : []);
  const items = (todos.data?.results ?? []).filter((t) => !shownBySetupCard.has(t.key));
  if (todos.isLoading || todos.error || items.length === 0) return null;

  const needed = items.filter((t) => t.severity === "blocker").length;
  return (
    <section className="space-y-3" aria-labelledby="admin-todos-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2
          id="admin-todos-heading"
          className="font-heading text-lg font-bold tracking-tight"
        >
          To do{todos.data?.term ? ` for ${todos.data.term.name}` : ""}
        </h2>
        <span className="text-sm text-ink/70">
          {items.length} {items.length === 1 ? "item" : "items"}
          {needed > 0 ? `, ${needed} needed now` : ""}
        </span>
      </div>
      <Card accentTop={needed > 0 ? "danger" : "warning"}>
        <CardBody>
          <ul className="divide-y divide-ink/15">
            {items.map((todo) => (
              <TodoRow key={todo.key} todo={todo} />
            ))}
          </ul>
        </CardBody>
      </Card>
    </section>
  );
}
