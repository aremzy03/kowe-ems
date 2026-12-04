"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Card, CardBody, EmptyState, Input, Label, PageHeader } from "@/components/ui";
import { academicsApi } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";

/**
 * The form teacher's class list with guardian contacts (item 11e).
 * Phone numbers are tap-to-call. No fees: that stays with the bursar.
 */
export default function TeacherClassPage() {
  const list = useQuery({
    queryKey: ["academics", "my-form-class"],
    queryFn: () => academicsApi.myFormClass(),
  });
  const [search, setSearch] = useState("");
  const q = search.trim().toLowerCase();
  const classes = list.data?.classes ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="My class"
        description={
          list.data?.term_name
            ? `Your form class this term (${list.data.term_name}), with parents' and guardians' phone numbers.`
            : "Your form class, with parents' and guardians' phone numbers."
        }
      />

      {list.isLoading ? (
        <p className="text-sm text-ink/70">Loading your class…</p>
      ) : list.isError ? (
        <p role="alert" className="text-sm text-danger">
          {formatApiError(list.error, "Could not load your class")}
        </p>
      ) : classes.length === 0 ? (
        <EmptyState
          headline="No form class"
          body="When an admin makes you form teacher of a class, its students and their guardians show up here."
        />
      ) : (
        <>
          <div className="max-w-sm">
            <Label htmlFor="class-search">Find a student</Label>
            <Input
              id="class-search"
              type="search"
              value={search}
              placeholder="Name, admission no. or guardian"
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          {classes.map((klass) => {
            const students = klass.students.filter((s) => {
              if (!q) return true;
              const haystack = [s.name, s.admission_number, ...s.guardians.map((g) => `${g.name} ${g.phone_number}`)]
                .join(" ")
                .toLowerCase();
              return haystack.includes(q);
            });
            return (
              <section key={`${klass.class_level}:${klass.arm}`} aria-label={klass.class_name} className="space-y-3">
                <h2 className="text-lg font-bold" style={{ fontFamily: "var(--font-heading)" }}>
                  {klass.class_name}{" "}
                  <span className="text-sm font-normal text-ink/65">
                    · {klass.students.length} {klass.students.length === 1 ? "student" : "students"}
                  </span>
                </h2>
                {students.length === 0 ? (
                  <p className="text-sm text-ink/70">No student matches.</p>
                ) : (
                  <Card>
                    <CardBody className="p-0">
                      <ul className="divide-y divide-rule">
                        {students.map((s) => (
                          <li key={s.id} className="grid gap-2 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
                            <div>
                              <p className="font-medium">{s.name}</p>
                              <p className="text-xs text-ink/60">
                                <span style={{ fontFamily: "var(--font-mono)" }}>{s.admission_number}</span>
                                {s.gender ? ` · ${s.gender}` : ""}
                              </p>
                            </div>
                            {s.guardians.length === 0 ? (
                              <p className="text-sm text-ink/60">No guardian on record</p>
                            ) : (
                              <ul className="space-y-1 text-sm">
                                {s.guardians.map((g, i) => (
                                  <li key={`${g.name}-${i}`} className="flex flex-wrap items-baseline justify-between gap-x-3">
                                    <span>
                                      {g.name}
                                      <span className="text-ink/60">
                                        {" "}
                                        · {g.relationship}
                                        {g.is_primary_contact ? " · primary" : ""}
                                      </span>
                                    </span>
                                    {g.phone_number ? (
                                      <a
                                        href={`tel:${g.phone_number.replace(/\s+/g, "")}`}
                                        className="font-medium underline underline-offset-2"
                                        style={{ fontFamily: "var(--font-mono)" }}
                                        aria-label={`Call ${g.name} on ${g.phone_number}`}
                                      >
                                        {g.phone_number}
                                      </a>
                                    ) : (
                                      <span className="text-xs text-ink/50">No phone</span>
                                    )}
                                  </li>
                                ))}
                              </ul>
                            )}
                          </li>
                        ))}
                      </ul>
                    </CardBody>
                  </Card>
                )}
              </section>
            );
          })}
        </>
      )}
    </div>
  );
}
