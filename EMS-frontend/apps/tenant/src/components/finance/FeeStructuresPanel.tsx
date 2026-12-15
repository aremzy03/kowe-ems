"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, buttonClass, Label, Select } from "@/components/ui";
import { NextStepLine, type NextAction } from "@/components/setup/StepTabs";
import { academicsApi, currentTerm, type ClassLevel, type Term } from "@/lib/api/academics";
import { formatApiError } from "@/lib/api/errors";
import { financeApi, type FeeStructure } from "@/lib/api/finance";
import { useFinanceBase } from "@/lib/finance/use-finance-base";
import { termLabel, termsInOrder } from "@/lib/terms";
import { AddFeeForm, type FeeDraft } from "./fees/AddFeeForm";
import { FeeGroups } from "./fees/FeeGroups";
import { UnbilledFeesNotice } from "./UnbilledFeesNotice";

const NO_TERMS: Term[] = [];
const NO_LEVELS: ClassLevel[] = [];
const NO_FEES: FeeStructure[] = [];

function focusSoon(id: string) {
  window.setTimeout(() => document.getElementById(id)?.focus(), 60);
}

function listNames(names: string[], max = 3) {
  if (names.length <= max) {
    return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0] ?? "";
  }
  return `${names.slice(0, max).join(", ")} and ${names.length - max} more`;
}

function CopyFeesPanel({
  term,
  sources,
  defaultSource,
  onClose,
  announce,
}: {
  term: Term;
  sources: Term[];
  defaultSource?: string;
  onClose: () => void;
  announce: (message: string) => void;
}) {
  const qc = useQueryClient();
  const [from, setFrom] = useState(defaultSource ?? sources[sources.length - 1]?.id ?? "");
  const [error, setError] = useState<string | null>(null);
  const copy = useMutation({
    mutationFn: () => financeApi.feeStructures.copy({ from_term: from, to_term: term.id }),
    onMutate: () => setError(null),
    onSuccess: (result) => {
      void qc.invalidateQueries({ queryKey: ["finance", "fee-structures"] });
      void qc.invalidateQueries({ queryKey: ["finance", "unbilled"] });
      announce(
        result.copied
          ? `Copied ${result.copied} ${result.copied === 1 ? "fee" : "fees"}${result.already_there ? `; ${result.already_there} were already set` : ""}. Check the amounts before billing.`
          : "Nothing new to copy: those fees are already set for this term.",
      );
      onClose();
    },
    onError: (err) => setError(formatApiError(err, "Could not copy the fees. Try again.")),
  });
  return (
    <form
      className="space-y-4 rounded-[var(--radius-nb)] border border-ink bg-paper-card p-4"
      aria-labelledby="copy-fees-title"
      onSubmit={(e) => {
        e.preventDefault();
        if (from && !copy.isPending) copy.mutate();
      }}
    >
      <h2 id="copy-fees-title" className="font-heading text-base font-semibold">
        Copy fees into {termLabel(term)}
      </h2>
      <div className="max-w-sm">
        <Label htmlFor="copy-fees-from">From</Label>
        <Select id="copy-fees-from" className="min-h-11" value={from} onChange={(e) => setFrom(e.target.value)}>
          {sources.map((t) => (
            <option key={t.id} value={t.id}>
              {termLabel(t)}
            </option>
          ))}
        </Select>
      </div>
      <p className="max-w-prose text-sm text-ink/75">
        Every fee comes across with its amount and whether it is optional. A class that already has a fee of the same name
        keeps its own.
      </p>
      {error ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" className="min-h-11" disabled={!from || copy.isPending}>
          {copy.isPending ? "Copying…" : "Copy fees"}
        </Button>
        <Button type="button" size="sm" variant="ghost" className="min-h-11" onClick={onClose}>
          Close
        </Button>
      </div>
    </form>
  );
}

type FeeStructuresPanelProps = {
  /** When false, omit the outer section heading (page already has PageHeader). */
  showHeading?: boolean;
};

/**
 * Fee structures for one term: add a fee to many classes at once, mark
 * extras optional, copy a term's fees forward, and see what each class pays.
 * Used by the admin and bursar fee structure pages.
 */
export function FeeStructuresPanel({ showHeading = true }: FeeStructuresPanelProps) {
  const router = useRouter();
  const financeBase = useFinanceBase();
  const generateHref = `${financeBase === "/bursar" ? "/bursar" : "/admin/finance"}/invoices/generate`;

  const terms = useQuery({ queryKey: ["academics", "terms"], queryFn: () => academicsApi.terms.list() });
  const levels = useQuery({ queryKey: ["academics", "class-levels"], queryFn: () => academicsApi.classLevels.list() });
  const termList = useMemo(() => termsInOrder(terms.data ?? NO_TERMS), [terms.data]);
  const levelList = levels.data ?? NO_LEVELS;

  const [termId, setTermId] = useState("");
  // ?term= is read once on mount and written back on change, so a refresh keeps it.
  useEffect(() => {
    const fromUrl = new URLSearchParams(window.location.search).get("term");
    if (fromUrl) setTermId(fromUrl);
  }, []);
  const term = termList.find((t) => t.id === termId) ?? currentTerm(termList) ?? termList[termList.length - 1];

  const fees = useQuery({
    queryKey: ["finance", "fee-structures", { term: term?.id }],
    queryFn: () => financeApi.feeStructures.list(term!.id),
    enabled: Boolean(term),
  });
  const feeList = fees.data ?? NO_FEES;
  const coverage = useQuery({
    queryKey: ["finance", "fee-structures", "coverage", { term: term?.id }],
    queryFn: () => financeApi.feeStructures.coverage(term!.id),
    enabled: Boolean(term),
  });

  const termIndex = term ? termList.findIndex((t) => t.id === term.id) : -1;
  const previousTerm = termIndex > 0 ? termList[termIndex - 1] : undefined;
  const previousFees = useQuery({
    queryKey: ["finance", "fee-structures", { term: previousTerm?.id }],
    queryFn: () => financeApi.feeStructures.list(previousTerm!.id),
    enabled: Boolean(previousTerm) && fees.isSuccess && !feeList.length,
  });
  const canCopyPrevious = Boolean(previousTerm) && fees.isSuccess && !feeList.length && (previousFees.data?.length ?? 0) > 0;

  /** The add form: closed, open empty, or open with a draft ("Add to more classes"). */
  const [adding, setAdding] = useState<{ draft?: FeeDraft; seq: number } | null>(null);
  const [copying, setCopying] = useState(false);
  const seq = useRef(0);
  function openAdd(draft?: FeeDraft) {
    seq.current += 1;
    setCopying(false);
    setAdding({ draft, seq: seq.current });
    window.setTimeout(() => {
      document.getElementById("add-fee-title")?.scrollIntoView({ block: "start", behavior: "smooth" });
      document.getElementById("fee-name")?.focus({ preventScroll: true });
    }, 60);
  }

  const [statusText, setStatusText] = useState("");
  const statusSeq = useRef(0);
  function announce(message: string) {
    const n = statusSeq.current + 1;
    statusSeq.current = n;
    setStatusText("");
    window.setTimeout(() => {
      if (statusSeq.current === n) setStatusText(message);
    }, 40);
    window.setTimeout(() => {
      if (statusSeq.current === n) setStatusText("");
    }, 5000);
  }

  const loaded = terms.isSuccess && levels.isSuccess && (!term || (fees.isSuccess && coverage.isSuccess));
  const loadError = [terms, levels, fees].find((q) => q.isError)?.error;
  // Same rule as the setup checklist: classes with students and no required fee.
  const missingIds = new Set(coverage.data?.missing ?? []);
  const noRequiredFee = levelList.filter((level) => missingIds.has(level.id));

  let nextAction: NextAction | null = null;
  if (!term) {
    nextAction = {
      tab: "fees",
      text: "Set up the school year first: fees belong to a term.",
      button: "Go to Academics",
      go: () => router.push("/admin/academics?tab=terms"),
    };
  } else if (!levelList.length) {
    nextAction = {
      tab: "fees",
      text: "Add your classes first; each fee is set per class.",
      button: "Add classes",
      go: () => router.push("/admin/academics?tab=classes"),
    };
  } else if (canCopyPrevious && previousTerm) {
    nextAction = {
      tab: "fees",
      text: `${termLabel(term)} has no fees yet. Copy ${termLabel(previousTerm)}'s fees, then change what is different.`,
      button: `Copy from ${previousTerm.name} term`,
      go: () => {
        setAdding(null);
        setCopying(true);
        focusSoon("copy-fees-from");
      },
    };
  } else if (!feeList.length) {
    nextAction = {
      tab: "fees",
      text: "No fees for this term yet. Start with the one every student pays, like tuition, and add it to every class at once.",
      button: "Add the first fee",
      go: () => openAdd(),
    };
  } else if (noRequiredFee.length) {
    nextAction = {
      tab: "fees",
      text: `${listNames(noRequiredFee.map((l) => l.name))} ${noRequiredFee.length === 1 ? "has" : "have"} no required fee yet, so ${noRequiredFee.length === 1 ? "its" : "their"} students would not be billed.`,
      button: `Add a fee for ${noRequiredFee.length === 1 ? noRequiredFee[0].name : `these ${noRequiredFee.length} classes`}`,
      go: () => openAdd({ classIds: noRequiredFee.map((l) => l.id) }),
    };
  }

  const copySources = termList.filter((t) => t.id !== term?.id);

  return (
    <div className="space-y-6">
      {showHeading ? <h2 className="font-heading text-lg font-bold tracking-tight">Fee structures</h2> : null}

      <p
        role="status"
        aria-live="polite"
        aria-atomic="true"
        className={
          statusText
            ? "sticky top-0 z-10 rounded-[var(--radius-nb)] border border-rule bg-paper px-3 py-2 text-sm font-medium text-ink"
            : "sr-only"
        }
      >
        {statusText}
      </p>

      {loadError ? (
        <p role="alert" className="text-sm font-medium text-danger-ink">
          {formatApiError(loadError, "Could not load fees. Refresh to try again.")}
        </p>
      ) : null}

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="w-full max-w-xs">
          <Label htmlFor="fees-term">Term</Label>
          <Select
            id="fees-term"
            className="min-h-11"
            value={term?.id ?? ""}
            disabled={!termList.length}
            onChange={(e) => {
              setTermId(e.target.value);
              const url = new URL(window.location.href);
              url.searchParams.set("term", e.target.value);
              window.history.replaceState(window.history.state, "", url);
              setAdding(null);
              setCopying(false);
            }}
          >
            {!termList.length ? <option value="">{terms.isLoading ? "Loading…" : "No terms yet"}</option> : null}
            {termList.map((t) => (
              <option key={t.id} value={t.id}>
                {termLabel(t)}
                {t.is_active ? " (current)" : ""}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            className="min-h-11"
            aria-expanded={Boolean(adding)}
            disabled={!term || !levelList.length}
            onClick={() => (adding ? setAdding(null) : openAdd())}
          >
            Add a fee
          </Button>
          <Button
            variant="secondary"
            size="sm"
            className="min-h-11"
            aria-expanded={copying}
            disabled={!term || !copySources.length}
            onClick={() => {
              setAdding(null);
              setCopying(!copying);
              if (!copying) focusSoon("copy-fees-from");
            }}
          >
            Copy from another term
          </Button>
          <Link href={generateHref} className={buttonClass({ variant: "ghost", size: "sm", className: "min-h-11" })}>
            Generate invoices
          </Link>
        </div>
      </div>

      {term ? <UnbilledFeesNotice termId={term.id} /> : null}

      {loaded ? (
        <NextStepLine
          action={nextAction}
          doneText={`Every class has its fees for ${term ? termLabel(term) : "this term"}. Generate invoices when you are ready to bill.`}
        />
      ) : null}

      {term && copying ? (
        <CopyFeesPanel
          term={term}
          sources={copySources}
          defaultSource={previousTerm?.id}
          onClose={() => setCopying(false)}
          announce={announce}
        />
      ) : null}

      {term && adding ? (
        <div className="rounded-[var(--radius-nb)] border border-ink bg-paper-card p-4 shadow-nb-sm sm:p-6">
          <AddFeeForm
            key={adding.seq}
            term={term}
            levels={levelList}
            fees={feeList}
            draft={adding.draft}
            announce={announce}
            onDone={() => setAdding(null)}
          />
        </div>
      ) : null}

      {!loaded ? (
        <p className="text-sm text-ink/70">Loading…</p>
      ) : term && feeList.length ? (
        <FeeGroups fees={feeList} levels={levelList} onAddMore={openAdd} announce={announce} />
      ) : null}
    </div>
  );
}
