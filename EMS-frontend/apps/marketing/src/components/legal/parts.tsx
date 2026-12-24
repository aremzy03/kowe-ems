import { COMPANY } from "@/lib/company";

/** A company detail, or a marked placeholder while it is null. */
export function Detail({ value, label }: { value: string | null; label: string }) {
  if (value) return <>{value}</>;
  return (
    <mark className="rounded-nb-sm border border-dashed border-ink bg-wash-warning box-decoration-clone px-1.5 py-0.5 font-medium text-ink">
      [{label}]
    </mark>
  );
}

export function PrivacyEmail() {
  return <Email value={COMPANY.privacyEmail} label="Privacy email address" />;
}

export function SupportEmail() {
  return <Email value={COMPANY.supportEmail} label="Support email address" />;
}

function Email({ value, label }: { value: string | null; label: string }) {
  if (!value) return <Detail value={null} label={label} />;
  return <A href={`mailto:${value}`}>{value}</A>;
}

/** A note to ourselves. It goes away once the page is ready to publish. */
export function DraftNote({ ready, children }: { ready: boolean; children: React.ReactNode }) {
  if (ready) return null;
  return (
    <p className="rounded-nb border border-dashed border-ink bg-wash-warning px-3 py-2 text-[15px]">
      <strong>Draft note:</strong> {children}
    </p>
  );
}

export function A({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} className="break-words font-medium underline decoration-accent-1 decoration-2">
      {children}
    </a>
  );
}

export function PolicySection({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="mt-14 first:mt-0">
      <h2 id={id} className="scroll-mt-6 text-balance text-[1.6rem] font-bold leading-tight sm:text-[1.9rem]">
        {title}
      </h2>
      <div className="mt-4 max-w-[68ch] space-y-4 text-pretty leading-relaxed">{children}</div>
    </section>
  );
}

export function H3({ children }: { children: React.ReactNode }) {
  return <h3 className="pt-4 text-lg font-bold">{children}</h3>;
}

export function List({ children }: { children: React.ReactNode }) {
  return <ul className="list-disc space-y-2 pl-5 marker:text-accent-1">{children}</ul>;
}

/**
 * A table on wide screens. On a phone each row stacks, with the column name
 * above each value, so nothing scrolls sideways.
 */
export function PolicyTable({
  caption,
  head,
  rows,
}: {
  caption: string;
  head: string[];
  rows: React.ReactNode[][];
}) {
  return (
    <table role="table" className="block w-full border-t-[1.5px] border-ink text-left text-[15px] leading-normal sm:table">
      <caption className="sr-only">{caption}</caption>
      <thead role="rowgroup" className="sr-only sm:not-sr-only sm:table-header-group">
        <tr role="row">
          {head.map((h) => (
            <th
              key={h}
              role="columnheader"
              scope="col"
              className="border-b-[1.5px] border-ink bg-kraft px-3 py-2 font-heading font-bold"
            >
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody role="rowgroup" className="block sm:table-row-group">
        {rows.map((cells, r) => (
          <tr key={r} role="row" className="block border-b border-rule py-3 sm:table-row sm:py-0">
            {cells.map((cell, c) =>
              c === 0 ? (
                <th
                  key={c}
                  role="rowheader"
                  scope="row"
                  className={`block font-bold sm:table-cell sm:px-3 sm:py-3 sm:align-top ${head.length === 2 ? "sm:w-1/2" : "sm:w-[30%]"}`}
                >
                  {cell}
                </th>
              ) : (
                <td key={c} role="cell" className="mt-1.5 block sm:table-cell sm:px-3 sm:py-3 sm:align-top">
                  <span aria-hidden="true" className="block text-[13px] font-medium text-ink/70 sm:hidden">
                    {head[c]}
                  </span>
                  {cell}
                </td>
              ),
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
