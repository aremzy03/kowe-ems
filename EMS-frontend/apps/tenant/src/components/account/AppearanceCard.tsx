"use client";

import { Card, CardBody, CardHeader, CardTitle, ThemeSwitch } from "@/components/ui";

/** Light, dark, or follow the device. Saved in this browser only. */
export function AppearanceCard() {
  return (
    <Card>
      <CardHeader>
        <CardTitle as="h2">Appearance</CardTitle>
      </CardHeader>
      <CardBody className="space-y-3">
        <p className="text-sm text-ink/80">
          Auto matches your phone or computer. Your choice applies to this browser.
        </p>
        <ThemeSwitch className="max-w-xs" />
      </CardBody>
    </Card>
  );
}
