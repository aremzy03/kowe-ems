import type { ReactNode } from "react";
import { NoReplay } from "@/components/analytics/no-replay";

// Not recorded in session replay: student records, secrets (playbook D10).
export default function Layout({ children }: { children: ReactNode }) {
  return <NoReplay>{children}</NoReplay>;
}
