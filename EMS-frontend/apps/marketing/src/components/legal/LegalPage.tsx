import { SubpageHeader } from "@/components/SubpageHeader";
import { LegalLinks } from "./LegalLinks";
import { Detail } from "./parts";

/**
 * The shell of /privacy and /terms: title, draft banner, contents and the
 * sheet. While `ready` is false the page is marked as a draft, and production
 * shows a short note instead, so a draft is never read as the real thing.
 */
export function LegalPage({
  title,
  name,
  ready,
  effectiveDate,
  todo,
  contents,
  children,
}: {
  title: string;
  /** What the page calls itself mid-sentence: "policy", "agreement". */
  name: string;
  ready: boolean;
  effectiveDate: string | null;
  todo: string[];
  contents: { id: string; label: string }[];
  children: React.ReactNode;
}) {
  const hideDraft = !ready && process.env.WORKERS_CI_BRANCH === "main";
  return (
    <>
      <SubpageHeader />
      <main id="main" className="mx-auto max-w-[72rem] px-5 pb-20 pt-10 sm:px-8 sm:pt-14">
        <h1 className="text-balance font-heading text-[2.4rem] font-bold leading-[1] tracking-[-0.03em] sm:text-[3.25rem]">
          {title}
        </h1>
        {hideDraft ? (
          <p className="mt-4 max-w-[36rem] text-pretty text-lg leading-relaxed">
            We&apos;re still finishing this {name}. It will be here before Kowe opens to schools.
          </p>
        ) : (
          <>
            <p className="mt-4 text-lg">
              In force from <Detail value={effectiveDate} label="Effective date" />
            </p>
            {!ready && <DraftBanner name={name} todo={todo} />}
            <div className="mt-10 grid lg:grid-cols-[12rem_minmax(0,1fr)] lg:gap-12">
              <Contents items={contents} />
              <article className="min-w-0 rounded-nb-lg border border-ink bg-paper px-5 py-8 sm:px-10 sm:py-12">
                {children}
              </article>
            </div>
          </>
        )}
      </main>
      <footer className="mx-auto max-w-[72rem] px-5 pb-8 text-sm sm:px-8">
        <LegalLinks />
      </footer>
    </>
  );
}

function DraftBanner({ name, todo }: { name: string; todo: string[] }) {
  return (
    <div className="mt-6 max-w-[68ch] rounded-nb-lg border-2 border-ink bg-wash-warning p-5">
      <p className="font-heading text-lg font-bold">Draft. This {name} is not in force.</p>
      <p className="mt-1">Highlighted brackets are still to be filled in. Before publishing, these must also be done:</p>
      <ul className="mt-3 list-disc space-y-1.5 pl-5 text-[15px]">
        {todo.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

function Contents({ items }: { items: { id: string; label: string }[] }) {
  const links = (
    <ul className="space-y-0.5">
      {items.map((c) => (
        <li key={c.id}>
          <a href={`#${c.id}`} className="block py-1.5 underline decoration-transparent hover:decoration-accent-1">
            {c.label}
          </a>
        </li>
      ))}
    </ul>
  );
  return (
    <>
      <details className="mb-6 rounded-nb-lg border border-ink bg-paper-card px-4 lg:hidden">
        <summary className="cursor-pointer py-3 font-heading font-bold">On this page</summary>
        <nav aria-label="On this page" className="pb-3">
          {links}
        </nav>
      </details>
      <nav aria-label="On this page" className="sticky top-6 hidden max-h-[calc(100dvh-3rem)] self-start overflow-y-auto text-[15px] lg:block">
        <p className="mb-2 font-heading font-bold">On this page</p>
        {links}
      </nav>
    </>
  );
}
