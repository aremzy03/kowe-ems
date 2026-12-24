"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  CardTitle,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Pager,
  Select,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
} from "@/components/ui";
import { ConfirmDeleteModal, Modal } from "@/components/ui/client";
import { ApiRequestError } from "@/lib/api/client";
import { formatApiError, mapDrfErrors } from "@/lib/api/errors";
import { useAuth } from "@/lib/auth/auth-provider";
import {
  membershipsApi,
  type MembershipRole,
  type SchoolMembership,
  type StaffRole,
} from "@/lib/api/memberships";
import { LIST_PAGE_SIZE } from "@/lib/api/paginate";
import { useClampPage, useListParams } from "@/lib/list-params";

const MEMBER_FILTERS = { q: "", role: "" };
const INVITE_FILTERS = { q: "" };
const STAFF_ROLE_FILTERS: { value: string; label: string }[] = [
  { value: "", label: "All roles" },
  { value: "admin", label: "Admins" },
  { value: "teacher", label: "Teachers" },
  { value: "bursar", label: "Bursars" },
];

const STAFF_ROLES: StaffRole[] = ["teacher", "bursar", "admin"];

function fullName(m: SchoolMembership) {
  return [m.first_name, m.last_name].filter(Boolean).join(" ");
}

function memberName(m: SchoolMembership) {
  return fullName(m) || m.email;
}

const ROLE_LABEL: Record<StaffRole, string> = {
  admin: "Admin",
  teacher: "Teacher",
  bursar: "Bursar",
};

/** What actually changes for the person, shown before the admin confirms. */
function roleChangeEffects(from: StaffRole, to: StaffRole): string[] {
  const effects: string[] = [];
  if (to === "admin") {
    effects.push(
      "Full control of the school: staff and roles, students, results, fees, and the bank account that receives fee payments.",
    );
  }
  if (to === "bursar") {
    effects.push("Can manage fee structures, invoices and payments, including recording cash.");
  }
  if (to === "teacher") {
    effects.push("Can enter marks and attendance only for the classes they are assigned to.");
  }
  if (from === "teacher") {
    effects.push(
      "Loses mark entry, attendance and remarks for their assigned classes. Reassign those classes under Assignments.",
    );
  }
  if (from === "admin") {
    effects.push("Loses admin access immediately.");
  }
  if (from === "bursar" && to !== "admin") {
    // Admins keep fee access; only a move to teacher loses it.
    effects.push("Loses access to fees and payments.");
  }
  effects.push("The change applies straight away, including on any device they are signed in on.");
  return effects;
}

type PendingAction =
  | { kind: "role"; member: SchoolMembership; to: StaffRole }
  | { kind: "deactivate"; member: SchoolMembership }
  | { kind: "reactivate"; member: SchoolMembership }
  | { kind: "reset2fa"; member: SchoolMembership };

function formatDate(iso?: string) {
  if (!iso) return "—";
  return iso.slice(0, 10);
}

function roleBadgeVariant(role: MembershipRole) {
  if (role === "admin") return "info" as const;
  if (role === "bursar") return "warning" as const;
  return "default" as const;
}

export default function AdminStaffPage() {
  return (
    <Suspense fallback={null}>
      <AdminStaffInner />
    </Suspense>
  );
}

function AdminStaffInner() {
  const queryClient = useQueryClient();
  const { profile } = useAuth();
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [deleting, setDeleting] = useState<SchoolMembership | null>(null);
  const [naming, setNaming] = useState<SchoolMembership | null>(null);
  const [nameDraft, setNameDraft] = useState({ first_name: "", last_name: "" });
  const [nameError, setNameError] = useState<string | null>(null);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<StaffRole>("teacher");
  const [formError, setFormError] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Two paged lists on one page: members use m-prefixed URL keys, invites i-.
  const memberList = useListParams({ prefix: "m", defaults: MEMBER_FILTERS });
  const inviteList = useListParams({ prefix: "i", defaults: INVITE_FILTERS });
  const memberParams = {
    role: (memberList.filters.role || undefined) as StaffRole | undefined,
    search: memberList.filters.q,
    page: memberList.page,
  };
  const inviteParams = { search: inviteList.filters.q, page: inviteList.page };
  const members = useQuery({
    queryKey: ["memberships", "members", "page", memberParams],
    queryFn: () => membershipsApi.members.page(memberParams),
    placeholderData: keepPreviousData,
  });
  const invites = useQuery({
    queryKey: ["memberships", "invites", "page", inviteParams],
    queryFn: () => membershipsApi.invites.page(inviteParams),
    placeholderData: keepPreviousData,
  });
  useClampPage(memberList, members);
  useClampPage(inviteList, invites);
  const membersFiltered = Boolean(memberList.filters.q || memberList.filters.role);

  function resetInvite() {
    setEmail("");
    setRole("teacher");
    setFormError(null);
  }

  function invalidateStaff() {
    void queryClient.invalidateQueries({ queryKey: ["memberships"] });
  }

  const inviteMutation = useMutation({
    mutationFn: () =>
      membershipsApi.invites.create(email.trim().toLowerCase(), role),
    onSuccess: () => {
      setInviteOpen(false);
      resetInvite();
      setPageError(null);
      invalidateStaff();
    },
    onError: (err) => {
      if (err instanceof ApiRequestError) {
        setFormError(mapDrfErrors(err.data).form ?? err.message);
      } else {
        setFormError(err instanceof Error ? err.message : "Invite failed");
      }
    },
  });

  const updateMutation = useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: string;
      body: Partial<Pick<SchoolMembership, "role" | "is_active">>;
    }) => membershipsApi.members.update(id, body),
    onSuccess: () => {
      setPageError(null);
      setPending(null);
      invalidateStaff();
    },
    onError: (err) => {
      setPending(null);
      setPageError(formatApiError(err, "Could not update membership"));
    },
  });

  const nameMutation = useMutation({
    mutationFn: (args: { id: string; first_name: string; last_name: string }) =>
      membershipsApi.members.update(args.id, {
        first_name: args.first_name,
        last_name: args.last_name,
      }),
    onSuccess: () => {
      setNaming(null);
      setNameError(null);
      invalidateStaff();
    },
    onError: (err) => setNameError(formatApiError(err, "Could not save the name")),
  });

  const deactivateMutation = useMutation({
    mutationFn: (id: string) => membershipsApi.members.deactivate(id),
    onSuccess: () => {
      setPageError(null);
      setPending(null);
      invalidateStaff();
    },
    onError: (err) => {
      setPending(null);
      setPageError(formatApiError(err, "Could not deactivate membership"));
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (id: string) => membershipsApi.invites.revoke(id),
    onSuccess: () => {
      setPageError(null);
      invalidateStaff();
    },
    onError: (err) => {
      setPageError(formatApiError(err, "Could not revoke invite"));
    },
  });

  const resendMutation = useMutation({
    mutationFn: (id: string) => membershipsApi.invites.resend(id),
    onSuccess: (data) => {
      setPageError(null);
      setNotice(`Invite sent again to ${data.email}. It now lasts another 7 days.`);
      invalidateStaff();
    },
    onError: (err) => {
      setPageError(formatApiError(err, "Could not resend the invite"));
    },
  });

  const resetTwoFactorMutation = useMutation({
    mutationFn: (id: string) => membershipsApi.members.resetTwoFactor(id),
    onSuccess: (data) => {
      setPageError(null);
      setPending(null);
      setNotice(data.detail);
      invalidateStaff();
    },
    onError: (err) => {
      setPending(null);
      setPageError(formatApiError(err, "Could not reset two-factor sign-in"));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (member: SchoolMembership) => membershipsApi.members.deleteAccount(member.id),
    onSuccess: (data, member) => {
      setDeleting(null);
      setPageError(null);
      setNotice(
        data.account_deleted
          ? `Deleted ${memberName(member)}.`
          : `Deleted ${memberName(member)} from this school. Their account is still used elsewhere on Kowe.`,
      );
      invalidateStaff();
    },
  });

  const rowBusy =
    updateMutation.isPending || deactivateMutation.isPending || resetTwoFactorMutation.isPending;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Staff"
        description="Teachers, bursars, and admins at this school"
        actions={
          <div className="flex flex-wrap gap-2">
            <Link href="/admin/staff/import">
              <Button size="sm" variant="secondary">
                Import staff
              </Button>
            </Link>
            <Button size="sm" onClick={() => setInviteOpen(true)}>
              Invite staff
            </Button>
          </div>
        }
      />

      {pageError ? <p className="text-sm text-danger-ink">{pageError}</p> : null}
      {notice ? (
        <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-success px-3 py-2 text-sm">
          {notice}
        </p>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Members</CardTitle>
        </CardHeader>
        <div className="flex flex-wrap items-end gap-3 border-b border-ink/15 px-4 pb-4">
          <div className="min-w-0 w-full sm:w-72">
            <Label htmlFor="staff-search">Search</Label>
            <Input
              id="staff-search"
              type="search"
              placeholder="Name or email"
              autoComplete="off"
              value={memberList.searchInput}
              onChange={(e) => memberList.setSearch(e.target.value)}
            />
          </div>
          <div className="w-full sm:w-44">
            <Label htmlFor="staff-role">Role</Label>
            <Select
              id="staff-role"
              value={memberList.filters.role}
              onChange={(e) => memberList.setFilter("role", e.target.value)}
            >
              {STAFF_ROLE_FILTERS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <CardBody className="p-0 sm:p-0">
          {members.isLoading ? (
            <p className="p-4 text-sm text-ink/70">Loading…</p>
          ) : members.isError ? (
            <p className="p-4 text-sm text-danger-ink">
              {formatApiError(members.error, "Failed to load staff")}
            </p>
          ) : (members.data?.count ?? 0) === 0 && membersFiltered ? (
            <div className="p-4">
              <EmptyState headline="No staff match" body="Try another name, email or role." />
            </div>
          ) : (members.data?.count ?? 0) === 0 ? (
            <div className="p-4">
              <EmptyState
                headline="No staff yet"
                body="Invite a teacher, bursar, or admin. They appear here after accepting."
              />
            </div>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Name</TH>
                  <TH>Email</TH>
                  <TH>Role</TH>
                  <TH>Status</TH>
                  <TH className="whitespace-nowrap">Two-factor</TH>
                  <TH>Joined</TH>
                  <TH>Actions</TH>
                </TR>
              </THead>
              <TBody>
                {(members.data?.results ?? []).map((m) => (
                  <TR key={m.id}>
                    <TD className="text-sm">
                      {fullName(m) ? (
                        fullName(m)
                      ) : (
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="text-ink/70">No name yet</span>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setNameDraft({ first_name: "", last_name: "" });
                              setNameError(null);
                              setNaming(m);
                            }}
                          >
                            Add name
                          </Button>
                        </span>
                      )}
                    </TD>
                    <TD className="text-sm">{m.email}</TD>
                    <TD>
                      <Select
                        aria-label={`Role for ${m.email}`}
                        value={STAFF_ROLES.includes(m.role as StaffRole) ? m.role : "teacher"}
                        disabled={rowBusy}
                        onChange={(e) =>
                          // Never apply on select: confirm first. The select
                          // stays on the current role until confirmed.
                          setPending({
                            kind: "role",
                            member: m,
                            to: e.target.value as StaffRole,
                          })
                        }
                      >
                        <option value="teacher">Teacher</option>
                        <option value="bursar">Bursar</option>
                        <option value="admin">Admin</option>
                      </Select>
                    </TD>
                    <TD>
                      <Badge variant={m.is_active ? "success" : "danger"}>
                        {m.is_active ? "active" : "inactive"}
                      </Badge>
                    </TD>
                    <TD className="whitespace-nowrap text-sm">
                      {m.role === "teacher" ? (
                        <span className="text-ink/70">Not used</span>
                      ) : m.has_two_factor ? (
                        <Badge variant="success">On</Badge>
                      ) : (
                        <Badge variant="warning">Not set up</Badge>
                      )}
                    </TD>
                    <TD
                      style={{ fontFamily: "var(--font-mono)" }}
                      className="whitespace-nowrap text-sm"
                    >
                      {formatDate(m.joined_at)}
                    </TD>
                    <TD>
                      <div className="flex flex-wrap gap-1">
                      {m.has_two_factor && m.user !== profile?.id ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={rowBusy}
                          onClick={() => setPending({ kind: "reset2fa", member: m })}
                        >
                          Reset two-factor
                        </Button>
                      ) : null}
                      {m.is_active ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={rowBusy}
                          onClick={() => setPending({ kind: "deactivate", member: m })}
                        >
                          Deactivate
                        </Button>
                      ) : (
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={rowBusy}
                          onClick={() => setPending({ kind: "reactivate", member: m })}
                        >
                          Reactivate
                        </Button>
                      )}
                      {!m.is_active ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={rowBusy}
                          onClick={() => {
                            deleteMutation.reset();
                            setDeleting(m);
                          }}
                        >
                          Delete
                        </Button>
                      ) : null}
                      </div>
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardBody>
        {(members.data?.count ?? 0) > 0 ? (
          <div className="border-t border-ink/15 px-4 py-3">
            <Pager
              label="Staff members"
              page={memberList.page}
              pageSize={LIST_PAGE_SIZE}
              count={members.data?.count ?? 0}
              onPage={memberList.setPage}
              busy={members.isFetching}
              noun={["member", "members"]}
            />
          </div>
        ) : null}
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Pending invites</CardTitle>
        </CardHeader>
        <div className="border-b border-ink/15 px-4 pb-4">
          <div className="min-w-0 w-full sm:w-72">
            <Label htmlFor="invite-search">Search</Label>
            <Input
              id="invite-search"
              type="search"
              placeholder="Email or name"
              autoComplete="off"
              value={inviteList.searchInput}
              onChange={(e) => inviteList.setSearch(e.target.value)}
            />
          </div>
        </div>
        <CardBody className="p-0 sm:p-0">
          {invites.isLoading ? (
            <p className="p-4 text-sm text-ink/70">Loading…</p>
          ) : invites.isError ? (
            <p className="p-4 text-sm text-danger-ink">
              {formatApiError(invites.error, "Failed to load invites")}
            </p>
          ) : (invites.data?.count ?? 0) === 0 ? (
            <p className="p-4 text-sm text-ink/70">
              {inviteList.filters.q ? "No pending invites match." : "No pending invites."}
            </p>
          ) : (
            <Table>
              <THead>
                <TR>
                  <TH>Person</TH>
                  <TH>Role</TH>
                  <TH>Classes on accepting</TH>
                  <TH>Expires</TH>
                  <TH>Actions</TH>
                </TR>
              </THead>
              <TBody>
                {(invites.data?.results ?? []).map((inv) => (
                  <TR key={inv.id}>
                    <TD className="text-sm">
                      {inv.first_name || inv.last_name ? (
                        <span className="block font-medium">
                          {[inv.first_name, inv.last_name].filter(Boolean).join(" ")}
                        </span>
                      ) : null}
                      <span className={inv.first_name || inv.last_name ? "block text-xs text-ink/70" : ""}>
                        {inv.email}
                      </span>
                    </TD>
                    <TD>
                      <Badge variant={roleBadgeVariant(inv.role)}>{inv.role}</Badge>
                    </TD>
                    <TD className="text-sm">
                      {inv.classes?.length ? (
                        <ul className="space-y-0.5">
                          {inv.classes.map((c) => (
                            <li key={c}>{c}</li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-ink/70">—</span>
                      )}
                    </TD>
                    <TD
                      style={{ fontFamily: "var(--font-mono)" }}
                      className="text-sm"
                    >
                      {formatDate(inv.expires_at)}
                    </TD>
                    <TD>
                      <div className="flex gap-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={resendMutation.isPending}
                          onClick={() => resendMutation.mutate(inv.id)}
                        >
                          Resend
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={revokeMutation.isPending}
                          onClick={() => revokeMutation.mutate(inv.id)}
                        >
                          Revoke
                        </Button>
                      </div>
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardBody>
        {(invites.data?.count ?? 0) > 0 ? (
          <div className="border-t border-ink/15 px-4 py-3">
            <Pager
              label="Staff invites"
              page={inviteList.page}
              pageSize={LIST_PAGE_SIZE}
              count={invites.data?.count ?? 0}
              onPage={inviteList.setPage}
              busy={invites.isFetching}
              noun={["invite", "invites"]}
            />
          </div>
        ) : null}
      </Card>

      <Modal
        open={inviteOpen}
        onClose={() => {
          setInviteOpen(false);
          resetInvite();
        }}
        title="Invite staff"
        footer={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setInviteOpen(false);
                resetInvite();
              }}
            >
              Cancel
            </Button>
            <Button
              size="sm"
              onClick={() => inviteMutation.mutate()}
              disabled={inviteMutation.isPending || !email.includes("@")}
            >
              {inviteMutation.isPending ? "Sending…" : "Send invite"}
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <div>
            <Label htmlFor="invite-email">Email</Label>
            <Input
              id="invite-email"
              type="email"
              placeholder="teacher@example.ng"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div>
            <Label htmlFor="invite-role">Role</Label>
            <Select
              id="invite-role"
              value={role}
              onChange={(e) => setRole(e.target.value as StaffRole)}
            >
              <option value="teacher">Teacher</option>
              <option value="bursar">Bursar</option>
              <option value="admin">Admin</option>
            </Select>
          </div>
          {formError ? <p className="text-sm text-danger-ink">{formError}</p> : null}
        </div>
            </Modal>

      <ConfirmDeleteModal
        open={deleting !== null}
        onClose={() => !deleteMutation.isPending && setDeleting(null)}
        onConfirm={() => deleting && deleteMutation.mutate(deleting)}
        title={`Delete ${deleting ? memberName(deleting) : "this person"}?`}
        description="This cannot be undone. Their sign-in and email are deleted, unless another school on Kowe uses their account. Marks, attendance and payments they recorded stay, with their name for two years."
        pending={deleteMutation.isPending}
        error={deleteMutation.isError ? formatApiError(deleteMutation.error, "Could not delete this person") : null}
      />

      <Modal
        open={pending !== null}
        onClose={() => !rowBusy && setPending(null)}
        title={
          pending?.kind === "role"
            ? "Change role"
            : pending?.kind === "deactivate"
              ? "Deactivate staff member"
              : pending?.kind === "reset2fa"
                ? "Reset two-factor sign-in"
                : "Reactivate staff member"
        }
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setPending(null)} disabled={rowBusy}>
              Cancel
            </Button>
            <Button
              size="sm"
              variant={pending?.kind === "reactivate" ? "primary" : "destructive"}
              disabled={rowBusy}
              onClick={() => {
                if (!pending) return;
                if (pending.kind === "role") {
                  updateMutation.mutate({ id: pending.member.id, body: { role: pending.to } });
                } else if (pending.kind === "deactivate") {
                  deactivateMutation.mutate(pending.member.id);
                } else if (pending.kind === "reset2fa") {
                  resetTwoFactorMutation.mutate(pending.member.id);
                } else {
                  updateMutation.mutate({ id: pending.member.id, body: { is_active: true } });
                }
              }}
            >
              {rowBusy
                ? "Saving…"
                : pending?.kind === "role"
                  ? `Make ${ROLE_LABEL[pending.to].toLowerCase()}`
                  : pending?.kind === "deactivate"
                    ? "Deactivate"
                    : pending?.kind === "reset2fa"
                      ? "Reset two-factor"
                      : "Reactivate"}
            </Button>
          </>
        }
      >
        {pending ? (
          <div className="space-y-3 text-sm">
            {pending.kind === "role" ? (
              <>
                <p>
                  Change <span className="font-semibold">{memberName(pending.member)}</span> from{" "}
                  <span className="font-semibold">
                    {ROLE_LABEL[pending.member.role as StaffRole] ?? pending.member.role}
                  </span>{" "}
                  to <span className="font-semibold">{ROLE_LABEL[pending.to]}</span>?
                </p>
                <ul className="list-disc space-y-1 pl-5 text-ink/80">
                  {roleChangeEffects(pending.member.role as StaffRole, pending.to).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              </>
            ) : pending.kind === "deactivate" ? (
              <>
                <p>
                  <span className="font-semibold">{memberName(pending.member)}</span> won&apos;t be
                  able to sign in to this school. Their past marks, attendance and payment records
                  stay.
                </p>
                <p className="text-ink/70">You can reactivate them at any time, or delete them after this.</p>
              </>
            ) : pending.kind === "reset2fa" ? (
              <>
                <p>
                  <span className="font-semibold">{memberName(pending.member)}</span>&apos;s
                  authenticator app will stop working and they will be signed out everywhere.
                </p>
                <p className="text-ink/80">
                  At their next sign-in they scan a new QR code with their phone. Only do this
                  if you&apos;ve confirmed it&apos;s really them asking (for example, a lost or
                  replaced phone). It also applies at any other school they sign in to on Kowe.
                </p>
              </>
            ) : (
              <p>
                <span className="font-semibold">{memberName(pending.member)}</span> will be able to
                sign in again as{" "}
                {ROLE_LABEL[pending.member.role as StaffRole] ?? pending.member.role}.
              </p>
            )}
            {pending.member.user === profile?.id && pending.kind !== "reactivate" ? (
              <p className="rounded-[var(--radius-nb-sm)] border-[1.5px] border-ink bg-wash-warning px-3 py-2 font-medium">
                This is your own account. You will lose access to this page as soon as you confirm.
              </p>
            ) : null}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={naming !== null}
        onClose={() => !nameMutation.isPending && setNaming(null)}
        title="Add name"
        footer={
          <>
            <Button variant="secondary" size="sm" onClick={() => setNaming(null)} disabled={nameMutation.isPending}>
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={
                nameMutation.isPending || !(nameDraft.first_name.trim() || nameDraft.last_name.trim())
              }
              onClick={() =>
                naming &&
                nameMutation.mutate({
                  id: naming.id,
                  first_name: nameDraft.first_name.trim(),
                  last_name: nameDraft.last_name.trim(),
                })
              }
            >
              {nameMutation.isPending ? "Saving…" : "Save name"}
            </Button>
          </>
        }
      >
        {naming ? (
          <div className="space-y-3 text-sm">
            <p className="text-ink/80">
              For <span className="font-semibold">{naming.email}</span>. After this, they can
              change their name themselves from their profile.
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <Label htmlFor="staff-first">First name</Label>
                <Input
                  id="staff-first"
                  value={nameDraft.first_name}
                  onChange={(e) => setNameDraft((d) => ({ ...d, first_name: e.target.value }))}
                />
              </div>
              <div>
                <Label htmlFor="staff-last">Last name</Label>
                <Input
                  id="staff-last"
                  value={nameDraft.last_name}
                  onChange={(e) => setNameDraft((d) => ({ ...d, last_name: e.target.value }))}
                />
              </div>
            </div>
            {nameError ? <p className="text-danger-ink">{nameError}</p> : null}
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
