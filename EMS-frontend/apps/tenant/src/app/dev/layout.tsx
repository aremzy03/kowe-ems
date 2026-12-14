import { notFound } from "next/navigation";
import type { ReactNode } from "react";

/** /dev/* pages are for local work only: deployed builds answer 404. */
export default function DevLayout({ children }: { children: ReactNode }) {
  if (process.env.NODE_ENV === "production") notFound();
  return children;
}
