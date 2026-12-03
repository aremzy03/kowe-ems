"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Badge, Card, CardBody, type BadgeVariant } from "@/components/ui";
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

function TodoRow({ todo }: { todo: AdminTodo }) {
  const { label, variant } = severity[todo.severity];
  const shown = todo.items.slice(0, MAX_ITEMS);
  const more = todo.items.length - shown.length;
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
      <Link
        href={todo.href}
        className="shrink-0 self-start whitespace-nowrap text-sm font-semibold text-accent-1 underline underline-offset-4 hover:no-underline"
      >
        Fix this →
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
  const items = todos.data?.results ?? [];
  if (todos.isLoading || todos.error || items.length === 0) return null;

  const needed = items.filter((t) => t.severity === "blocker").length;
  return (
    <section className="space-y-3" aria-labelledby="admin-todos-heading">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2
          id="admin-todos-heading"
          className="text-lg font-bold tracking-tight"
          style={{ fontFamily: "var(--font-heading)" }}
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
