import type { ReactNode } from "react";
import { NoReplay } from "@/components/analytics/no-replay";

// Not recorded in session replay: the QR code holds the TOTP secret (playbook D10).
export default function Layout({ children }: { children: ReactNode }) {
  return <NoReplay>{children}</NoReplay>;
}
