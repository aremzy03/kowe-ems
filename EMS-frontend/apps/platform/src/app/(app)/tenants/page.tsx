"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  ListCard,
  PageHeader,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { Toast } from "@/components/ui/client";
import { CreateTenantModal } from "@/components/tenants/CreateTenantModal";
import { fetchTenants } from "@/lib/api/platform";

function formatWhen(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function TenantsList() {
  const router = useRouter();
  const params = useSearchParams();
  const deleted = params.get("deleted");
  const [toast, setToast] = useState<string | null>(() =>
    deleted ? `${deleted} was deleted.` : null,
  );
  const queryClient = useQueryClient();
  const [creating, setCreating] = useState(false);
  const { data, isLoading, error } = useQuery({
    queryKey: ["platform", "tenants"],
    queryFn: () => fetchTenants(),
  });

  const tenants = data?.results ?? [];
  const rootDomain = data?.root_domain ?? "localhost";

  const newButton = (
    <Button onClick={() => setCreating(true)} disabled={!data}>
      New school
    </Button>
  );

  return (
    <div>
      <PageHeader
        title="Tenants"
        description="Every school on the platform. Open one to see its admins, bank account and revenue."
        actions={newButton}
      />

      {isLoading ? <p className="text-sm text-ink/70">Loading schools…</p> : null}
      {error ? (
        <p className="text-sm text-danger">
          {error instanceof Error ? error.message : "Failed to load"}
        </p>
      ) : null}

      {data && tenants.length === 0 ? (
        <EmptyState
          headline="No schools yet"
          body="Create the first school, and its admin gets an email invite to set it up."
          aside={null}
          primaryAction={newButton}
        />
      ) : null}

      {data && tenants.length > 0 ? (
        <div className="space-y-3 md:hidden">
          {tenants.map((row) => (
            <Link key={row.id} href={`/tenants/${row.id}`} className="block">
              <ListCard
                className="transition-shadow hover:shadow-nb-sm"
                title={row.school_name}
                meta={`Created ${formatWhen(row.created_at)}`}
                badge={
                  <Badge variant={row.is_active ? "success" : "warning"}>
                    {row.is_active ? "Active" : "Inactive"}
                  </Badge>
                }
                fields={[
                  { label: "Domain", value: row.primary_domain ?? "—", mono: Boolean(row.primary_domain) },
                  { label: "Schema", value: row.schema_name, mono: true },
                ]}
              />
            </Link>
          ))}
        </div>
      ) : null}

      {data && tenants.length > 0 ? (
        <Card className="hidden md:block">
          <CardBody className="p-0">
            <Table className="border-0 shadow-none">
              <THead>
                <TR>
                  <TH>School</TH>
                  <TH>Primary domain</TH>
                  <TH>Schema</TH>
                  <TH>Status</TH>
                  <TH>Created</TH>
                </TR>
              </THead>
              <TBody>
                {tenants.map((row) => (
                  <TR key={row.id}>
                    <TD className="font-medium">
                      <Link href={`/tenants/${row.id}`} className="underline-offset-2 hover:underline">
                        {row.school_name}
                      </Link>
                    </TD>
                    <TD style={{ fontFamily: "var(--font-mono)" }}>
                      {row.primary_domain ?? "—"}
                    </TD>
                    <TD style={{ fontFamily: "var(--font-mono)" }}>{row.schema_name}</TD>
                    <TD>
                      <Badge variant={row.is_active ? "success" : "warning"}>
                        {row.is_active ? "Active" : "Inactive"}
                      </Badge>
                    </TD>
                    <TD className="whitespace-nowrap text-ink/80">
                      {formatWhen(row.created_at)}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </CardBody>
        </Card>
      ) : null}

      <CreateTenantModal
        open={creating}
        rootDomain={rootDomain}
        onClose={() => setCreating(false)}
        onCreated={(tenant) => {
          setCreating(false);
          void queryClient.invalidateQueries({ queryKey: ["platform", "tenants"] });
          router.push(`/tenants/${tenant.id}?created=1${tenant.invite_sent ? "" : "&invite=failed"}`);
        }}
      />
      <Toast open={toast !== null} message={toast ?? ""} onClose={() => setToast(null)} />
    </div>
  );
}

export default function TenantsPage() {
  return (
    <Suspense fallback={<p className="text-sm text-ink/70">Loading schools…</p>}>
      <TenantsList />
    </Suspense>
  );
}
