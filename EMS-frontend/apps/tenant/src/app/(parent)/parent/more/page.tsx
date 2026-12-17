"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, CardBody, CardHeader, CardTitle, PageHeader, SectionError } from "@/components/ui";
import { schoolApi } from "@/lib/api/school";
import { useAppSession } from "@/lib/auth/use-app-session";
import { useParentChildren } from "@/lib/parent/children";

const MORE_LINKS = [
  { href: "/parent/account", label: "Your account" },
  { href: "/parent/students", label: "Linked students" },
  { href: "/parent/attendance", label: "Attendance" },
  { href: "/parent/timetable", label: "Timetable" },
  { href: "/parent/results", label: "Results" },
  { href: "/parent/fees", label: "Fees" },
  { href: "/parent/announcements", label: "School notices" },
  { href: "/parent/calendar", label: "School calendar" },
  { href: "/link-student", label: "Link another student" },
] as const;

export default function ParentMorePage() {
  const { displayName, schoolName, logout } = useAppSession();
  const { children } = useParentChildren();
  const school = useQuery({ queryKey: ["school-profile"], queryFn: () => schoolApi.get() });
  const s = school.data;
  const teachers = children.filter((c) => c.formTeacher);

  return (
    <div className="mx-auto w-full max-w-5xl space-y-4">
      <PageHeader title="More" description="Account, school contacts and links" />

      {/* School contacts (item 12h). A failed load says so rather than hiding the card. */}
      {school.isError && !s ? (
        <SectionError what="the school's contact details" error={school.error} onRetry={() => void school.refetch()} />
      ) : null}
      {s && (s.phone || s.email || s.address || teachers.length) ? (
        <Card>
          <CardHeader>
            <CardTitle as="h2">Contact the school</CardTitle>
          </CardHeader>
          <CardBody className="space-y-2 text-sm">
            {s.phone ? (
              <p>
                Phone:{" "}
                <a href={`tel:${s.phone.replace(/\s+/g, "")}`} className="font-mono font-medium underline">
                  {s.phone}
                </a>
              </p>
            ) : null}
            {s.email ? (
              <p>
                Email:{" "}
                <a href={`mailto:${s.email}`} className="font-medium underline">
                  {s.email}
                </a>
              </p>
            ) : null}
            {s.address ? <p className="whitespace-pre-line">{s.address}</p> : null}
            {teachers.map((c) => (
              <p key={c.id}>
                {c.name}&apos;s form teacher ({c.className}): <span className="font-medium">{c.formTeacher}</span>
              </p>
            ))}
          </CardBody>
        </Card>
      ) : null}

      <Card>
        <CardBody className="space-y-4">
          <div>
            <p className="font-heading font-bold">
              {displayName}
            </p>
            <p className="text-sm text-ink/70">{schoolName}</p>
          </div>
          <ul className="space-y-2">
            {MORE_LINKS.map((link) => (
              <li key={link.href}>
                <Link
                  href={link.href}
                  className="font-heading flex rounded-[var(--radius-nb-sm)] border border-ink/20 bg-paper px-4 py-2.5 text-sm font-semibold hover:bg-paper-tint"
                >
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
          <div>
            <Button variant="secondary" onClick={() => void logout()}>
              Log out
            </Button>
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
