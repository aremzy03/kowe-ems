"use client";

import { Suspense } from "react";
import { DiscountsPanel } from "@/components/finance/DiscountsPanel";

export default function DiscountsPage() {
  return (
    <Suspense fallback={null}>
      <DiscountsPanel />
    </Suspense>
  );
}
