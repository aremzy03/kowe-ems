"use client";

import { PageHeader } from "@/components/ui";
import { AnnouncementList } from "@/components/parent/AnnouncementList";

export default function ParentAnnouncementsPage() {
  return (
    <div className="mx-auto w-full max-w-5xl space-y-6">
      <PageHeader
        title="School notices"
        description="Announcements from the school for your children's classes"
      />
      <AnnouncementList />
    </div>
  );
}
