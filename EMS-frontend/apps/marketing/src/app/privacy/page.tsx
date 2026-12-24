import type { Metadata } from "next";
import Link from "next/link";
import { AnalyticsChoicesButton } from "@/components/AnalyticsConsent";
import { SubpageHeader } from "@/components/SubpageHeader";
import { A, Detail, DraftNote, H3, List, PolicySection, PolicyTable, PrivacyEmail } from "@/components/legal/parts";
import { COMPANY, PRIVACY_EFFECTIVE_DATE, PRIVACY_READY, PRIVACY_TODO } from "@/lib/company";

/** A draft must never be read as the real policy: production shows a short note instead. */
const HIDE_DRAFT = !PRIVACY_READY && process.env.WORKERS_CI_BRANCH === "main";

export const metadata: Metadata = {
  title: "Privacy Policy — Kowe",
  description: "What personal data Kowe collects about schools, staff, parents and students, why, who sees it, and your rights.",
  alternates: { canonical: "/privacy" },
  robots: PRIVACY_READY ? undefined : { index: false, follow: false },
};

const CONTENTS = [
  { id: "summary", label: "In short" },
  { id: "who", label: "Who is responsible" },
  { id: "collect", label: "What we collect" },
  { id: "use", label: "Why we use it" },
  { id: "children", label: "Children" },
  { id: "analytics", label: "Usage analytics" },
  { id: "cookies", label: "Cookies and storage" },
  { id: "share", label: "Who receives it" },
  { id: "abroad", label: "Outside Nigeria" },
  { id: "keep", label: "How long we keep it" },
  { id: "security", label: "How we protect it" },
  { id: "rights", label: "Your rights" },
  { id: "complain", label: "Complaints" },
  { id: "changes", label: "Changes" },
  { id: "contact", label: "Contact us" },
];

/**
 * The privacy policy. The facts come from DATA_PROCESSING_MAP.md at the repo
 * root; when the code changes what is collected, shared or kept, change both.
 * PRIVACY_POLICY.md at the repo root is a copy of this text: keep it in step.
 * Company details, and what must be true before publishing, are in lib/company.ts.
 */
export default function PrivacyPage() {
  return (
    <>
      <SubpageHeader />
      <main id="main" className="mx-auto max-w-[72rem] px-5 pb-20 pt-10 sm:px-8 sm:pt-14">
        <h1 className="text-balance font-heading text-[2.4rem] font-bold leading-[1] tracking-[-0.03em] sm:text-[3.25rem]">
          Privacy Policy
        </h1>
        {HIDE_DRAFT ? (
          <p className="mt-4 max-w-[36rem] text-pretty text-lg leading-relaxed">
            We&apos;re still finishing this policy. It will be here before Kowe opens to schools.
          </p>
        ) : (
          <Policy />
        )}
      </main>
      <footer className="mx-auto max-w-[72rem] px-5 pb-8 text-sm sm:px-8">
        <AnalyticsChoicesButton />
      </footer>
    </>
  );
}

function DraftBanner() {
  if (PRIVACY_READY) return null;
  return (
    <div className="mt-6 max-w-[68ch] rounded-nb-lg border-2 border-ink bg-wash-warning p-5">
      <p className="font-heading text-lg font-bold">Draft. This policy is not in force.</p>
      <p className="mt-1">
        Highlighted brackets wait for company details. Before publishing, these must also be done:
      </p>
      <ul className="mt-3 list-disc space-y-1.5 pl-5 text-[15px]">
        {PRIVACY_TODO.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

function Contents() {
  const links = (
    <ul className="space-y-0.5">
      {CONTENTS.map((c) => (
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

function Policy() {
  return (
    <>
      <p className="mt-4 text-lg">
        In force from <Detail value={PRIVACY_EFFECTIVE_DATE} label="Effective date" />
      </p>
      <DraftBanner />
      <div className="mt-10 grid lg:grid-cols-[12rem_minmax(0,1fr)] lg:gap-12">
        <Contents />
        <article className="min-w-0 rounded-nb-lg border border-ink bg-paper px-5 py-8 sm:px-10 sm:py-12">
          <PolicySection id="summary" title="In short">
            <p>
              Kowe is software that schools use for results, attendance, fees and messages to parents. This policy says
              what personal data that involves, what we do with it, and what you can ask us to do.
            </p>
            <List>
              <li>
                <strong>Your school is in charge of its records.</strong> We keep and process them for the school, on its
                instructions.
              </li>
              <li>
                <strong>We don&apos;t sell personal data or show adverts.</strong>
              </li>
              <li>
                <strong>Usage analytics are off unless you allow them.</strong> Kowe works the same either way.
              </li>
              <li>
                <strong>Most of the data is stored outside Nigeria,</strong> with the companies listed below.
              </li>
              <li>
                <strong>You can ask to see, correct or delete your data,</strong> and complain to the Nigeria Data
                Protection Commission.
              </li>
            </List>
          </PolicySection>

          <PolicySection id="who" title="Who is responsible for your data">
            <p>
              Kowe is run by <Detail value={COMPANY.legalName} label="Registered company name" />, registered in Nigeria
              with number <Detail value={COMPANY.registrationNumber} label="RC number" />, of{" "}
              <Detail value={COMPANY.address} label="Registered address" />. &ldquo;We&rdquo; and &ldquo;Kowe&rdquo; in
              this policy mean that company.
            </p>
            <p>The Nigeria Data Protection Act 2023 gives different duties to whoever decides how data is used:</p>
            <List>
              <li>
                <strong>Your school decides</strong> about student, parent and staff records: results, attendance, fees,
                contact details and the messages it sends. The school is the data controller, and we are its data
                processor. For these records, ask your school first.
              </li>
              <li>
                <strong>We decide</strong> about login accounts, sign-ups by school owners, the waitlist, security and
                usage analytics. For these we are the data controller, so ask us.
              </li>
            </List>
          </PolicySection>

          <PolicySection id="collect" title="What we collect">
            <H3>Students</H3>
            <p>Added by the school. Students don&apos;t have Kowe accounts.</p>
            <List>
              <li>Name, date of birth, gender, admission number and admission date</li>
              <li>Class, term, and whether they are active, withdrawn or graduated</li>
              <li>Scores, averages, class position, and remarks by teachers and the school admin</li>
              <li>Daily attendance and any note about it</li>
              <li>Fees, payments, debts, discounts, scholarships and waivers</li>
              <li>Report cards, receipts and transcripts</li>
            </List>
            <H3>Parents and guardians</H3>
            <List>
              <li>
                Name, phone number, email address and relationship to the student.{" "}
                <strong>The school usually gives us these</strong> before you first use Kowe
              </li>
              <li>If you create an account: your name, email address and password</li>
              <li>Whether you want messages by email or WhatsApp</li>
              <li>Your payments and transcript requests, and the invites and messages sent to you</li>
            </List>
            <H3>School staff</H3>
            <List>
              <li>Name, email address, role, classes and subjects, usually given by the school</li>
              <li>Password, two-step sign-in setup and last sign-in time</li>
              <li>The principal&apos;s name, title and signature, for report cards</li>
              <li>A history of important actions, such as changes to marks, payments and access</li>
            </List>
            <H3>School owners and visitors to kowe.app</H3>
            <List>
              <li>
                When you create a school: your name, email address, phone number, the school&apos;s details, your IP
                address, and when you accepted our terms
              </li>
              <li>The school&apos;s bank account, to receive fees. We keep only the last four digits of its number</li>
              <li>What you enter in the waitlist form, or write to us by email or WhatsApp</li>
            </List>
            <H3>Collected automatically</H3>
            <List>
              <li>
                Server logs: IP address, browser, and the address of each page or request, which can include words typed
                in a search box
              </li>
              <li>Cookies and browser storage, and usage analytics if you allow them. Both are explained below</li>
            </List>
            <H3>What we don&apos;t ask for</H3>
            <p>
              Kowe has no fields for religion, ethnicity, health, home address, NIN or BVN, and no student photos. We ask
              schools not to write health or other sensitive details in remarks and notes unless they need to. Parents
              enter card details with Paystack, not with us.
            </p>
          </PolicySection>

          <PolicySection id="use" title="Why we use it, and our legal basis">
            <p>
              For school records, the school chooses the legal basis and must be able to explain it. For everything else,
              the basis is ours. These are the bases in section 25 of the Act.
            </p>
            <PolicyTable
              caption="Purposes and legal bases"
              head={["What we do", "Legal basis"]}
              rows={[
                ["Keep student records, work out results, and make report cards and transcripts", "Decided by the school"],
                ["Record fees, take online payments and issue receipts", "Decided by the school"],
                ["Send school notices, fee reminders and parent invites", "Decided by the school"],
                ["Create and run your account", "Contract: we can’t give you an account without it"],
                ["Create a school when an owner signs up", "Contract"],
                ["Keep accounts secure, block abuse, and keep a history of important actions", "Legitimate interest: keeping schools’ records safe"],
                ["Answer your questions", "Legitimate interest: helping people who contact us"],
                ["Contact you about the waitlist you joined", "Consent"],
                ["Usage analytics", "Consent"],
                ["Keep records the law requires, such as payment records", "Legal obligation"],
              ]}
            />
            <p>
              <strong>No automated decisions.</strong> Kowe calculates averages and class positions from the marks
              teachers enter. It makes no decision about a student or anyone else on its own.
            </p>
          </PolicySection>

          <PolicySection id="children" title="Children">
            <p>
              Most students in Kowe are children. Their records come from the school, for their education. In
              Kowe, the school&apos;s staff and the parents linked to a student can open them, plus the few others listed
              under <A href="#share">Who receives it</A>. A parent links to a child with a code from the school.
            </p>
            <p>
              Accounts are for adults: staff, parents and guardians. We never use children&apos;s records for advertising
              or analytics. A parent or guardian can use the rights below on a child&apos;s behalf.
            </p>
            <DraftNote>
              the lawyer should confirm whether schools must collect parents&apos; consent at enrolment (GAID Art.
              18(1)(d), section 31 of the Act).
            </DraftNote>
          </PolicySection>

          <PolicySection id="analytics" title="Usage analytics, only if you allow them">
            <p>
              We ask before turning analytics on. They help us find what is slow or confusing and fix it. If you allow
              them, our analytics provider, PostHog, receives:
            </p>
            <List>
              <li>The pages you open, what you click and the errors you meet</li>
              <li>Your browser, device and approximate location, worked out from your IP address. PostHog is set not to keep the IP address</li>
              <li>
                <strong>When you&apos;re signed in:</strong> your account ID, first name, email address, role and school
              </li>
              <li>
                <strong>When you&apos;re signed in:</strong> a replay of how you moved through Kowe. Text, pictures and
                anything you type are hidden, and pages such as marks, results and transcripts are left out
              </li>
            </List>
            <p>
              On kowe.app itself there is no replay, and we don&apos;t send your name or email address. Replays are deleted
              after 30 days.
            </p>
            <p>
              <strong>To change your mind,</strong> open Account or Profile in Kowe and use &ldquo;Help improve
              Kowe&rdquo;, or choose &ldquo;Analytics choices&rdquo; at the bottom of kowe.app. It takes effect straight
              away.
            </p>
            <p>
              Whatever you choose, our servers count events such as &ldquo;results published&rdquo; and report their own
              errors. If you haven&apos;t allowed analytics, these don&apos;t include who you are.
            </p>
          </PolicySection>

          <PolicySection id="cookies" title="Cookies and browser storage">
            <p>These are needed for Kowe to work, so we don&apos;t ask first:</p>
            <PolicyTable
              caption="Cookies and browser storage Kowe needs"
              head={["What", "Why", "How long"]}
              rows={[
                ["Sign-in cookie", "Keeps you signed in", "7 days, or until you sign out"],
                ["Security cookie", "Stops other sites acting as you", "Up to 1 year"],
                ["Sign-in details for the open tab", "Your session and role", "Until you close the tab"],
                ["Your preferences", "Light or dark theme, the child you last viewed, your last school, prompts you closed", "Until you clear your browser"],
                ["Unfinished sign-up form", "So a refresh doesn’t lose your answers", "Until you close the tab"],
                ["Your analytics choice", "So we don’t ask on every visit to kowe.app", "Until you clear your browser"],
              ]}
            />
            <p>
              If you allow analytics, PostHog also stores an ID in your browser. We remove it when you turn analytics off
              or sign out. The sign-up page uses Cloudflare Turnstile to check that you&apos;re not a bot, and the waitlist
              form comes from Tally. Both may use their own cookies or storage.
            </p>
          </PolicySection>

          <PolicySection id="share" title="Who receives it">
            <p>We share data only with the companies that help us run Kowe, and only what each one needs:</p>
            <PolicyTable
              caption="Companies that receive personal data"
              head={["Company", "What it receives, and why", "Where"]}
              rows={[
                ["Contabo", "Hosts our servers and database, so it stores everything in Kowe", "European Union"],
                ["Cloudflare", "Carries and protects all traffic to Kowe. Stores documents, school logos, signatures and backups. Checks for bots at sign-up", "Worldwide network; stored files in Europe"],
                ["Paystack", "Takes online payments: the payer’s email address, the amount and references. Also the school’s name and bank account number. We don’t send the child’s name", "Nigeria and abroad"],
                ["Meta (WhatsApp)", "Delivers WhatsApp messages: the parent’s name and phone number, and the message, which can include the child’s name, class, linking code, school and amounts. Never scores", "United States and worldwide"],
                ["Resend", "Delivers email: names, email addresses, and the message with any receipt attached", "European Union"],
                ["PostHog", "Usage analytics, if you allow them, and error reports", "European Union"],
                ["Slack", "Alerts our team when something breaks. An alert can include technical error details", "United States and worldwide"],
                ["Tally", "Hosts the waitlist form and keeps the answers", "European Union"],
              ]}
            />
            <DraftNote>
              confirm the locations for Contabo, Cloudflare R2, Paystack and Tally with each provider.
            </DraftNote>
            <p>Other people can see some data too:</p>
            <List>
              <li>
                <strong>Your school&apos;s staff,</strong> according to their role, and <strong>parents</strong>, for the
                children linked to them.
              </li>
              <li>
                <strong>Anyone with a transcript&apos;s code</strong> can check that it is real. They see the
                student&apos;s name, admission number, school, sessions covered and dates, never scores.
              </li>
              <li>
                <strong>Our own team,</strong> when needed to run Kowe, fix a problem or help a school.
              </li>
              <li>
                <strong>Authorities or a court,</strong> when the law requires it.
              </li>
            </List>
          </PolicySection>

          <PolicySection id="abroad" title="Data stored outside Nigeria">
            <p>
              Most of the companies above store or handle data outside Nigeria, mainly in the European Union and the
              United States. Data protection law there is different from Nigeria&apos;s.
            </p>
            <p>
              The Act allows this where the company receiving the data must protect it to an adequate standard, for example
              under a contract, or where another condition in section 43 applies, such as the transfer being needed for a
              service you asked for. You can ask us which protection covers a transfer.
            </p>
            <DraftNote>
              the lawyer must confirm the basis for each transfer. The data processing agreements it relies on aren&apos;t
              signed yet.
            </DraftNote>
          </PolicySection>

          <PolicySection id="keep" title="How long we keep it">
            <PolicyTable
              caption="How long each kind of data is kept"
              head={["Data", "How long", "Why"]}
              rows={[
                ["Results, report cards, transcripts and the student details on them", "While the school uses Kowe", "Former students ask for transcripts years later"],
                ["Attendance, remarks and parent contacts", "The school decides, while it uses Kowe", "These are the school’s records"],
                ["Invoices, payments and receipts", "6 years after the payment", "Accounting and tax"],
                ["A school that leaves Kowe", "Deleted within 90 days, except payment records", "Time for the school to export its records"],
                ["Staff, access and activity history", "2 years", "Looking into misuse"],
                ["Accounts not linked to any school", "6 months", "In case you return or join another school"],
                ["Message and invite history", "1 year", "Checking whether a message arrived"],
                ["Raw payment notices from Paystack", "90 days", "Fixing payment problems"],
                ["Server logs", "30 days", "Security and fixing faults"],
                ["Completed school sign-ups", "While the school uses Kowe", "A record of who created the school"],
                ["Unfinished school sign-ups", "About 24 hours", "So you can finish"],
                ["Analytics replays", "30 days", "Finding and fixing problems"],
                ["Analytics events", "1 year", "Seeing what changes over time"],
                ["Waitlist answers", "6 months after Kowe opens", "Telling you when Kowe opens"],
                ["Backups", "Up to 35 days", "Recovering from a fault. Deleted data can stay in a backup for this long"],
              ]}
            />
            <DraftNote>
              of these, only unfinished sign-ups and replays are deleted automatically today.
            </DraftNote>
          </PolicySection>

          <PolicySection id="security" title="How we protect it">
            <List>
              <li>Each school&apos;s records are kept in their own separate part of the database.</li>
              <li>Connections to Kowe are encrypted.</li>
              <li>We never store your password itself, only a scrambled form that can&apos;t be read back.</li>
              <li>School admins, bursars and our own operators must use two-step sign-in.</li>
              <li>Staff see only what their role allows, and important changes are recorded.</li>
              <li>Repeated wrong passwords lock an account for a while.</li>
              <li>Report cards, receipts and transcripts are private files, opened only after a permission check.</li>
            </List>
            <p>
              No system is perfectly safe. If a breach is likely to put people at risk, we tell the Nigeria Data Protection
              Commission within 72 hours of learning of it, and tell you straight away if the risk to you is high. If it
              involves a school&apos;s records, we tell the school so it can do the same.
            </p>
          </PolicySection>

          <PolicySection id="rights" title="Your rights">
            <p>Under the Act you can ask to:</p>
            <List>
              <li><strong>See your data</strong> and get a copy in a common electronic format</li>
              <li><strong>Correct it</strong> if it is wrong, incomplete or out of date</li>
              <li><strong>Delete it</strong> when there is no longer a lawful reason to keep it</li>
              <li><strong>Limit its use</strong> while a request or dispute is being settled</li>
              <li><strong>Object</strong> to a use based on legitimate interest</li>
              <li><strong>Withdraw consent</strong> at any time. It doesn&apos;t affect what happened before</li>
              <li><strong>Move your data</strong> to another service</li>
              <li><strong>Question an automated decision.</strong> Kowe makes none today</li>
            </List>
            <p>
              <strong>For school records,</strong> such as a mark, an attendance entry or a phone number the school holds,
              ask the school. If you ask us, we&apos;ll pass it on and help the school answer.
            </p>
            <p>
              <strong>For your account, a sign-up or analytics,</strong> write to <PrivacyEmail />. We reply within 30 days,
              usually free of charge. We may ask you to prove who you are, so we don&apos;t give your data to someone else.
            </p>
            <p>
              Sometimes we or the school must keep something, such as a payment record. If so, we&apos;ll tell you why.
            </p>
          </PolicySection>

          <PolicySection id="complain" title="Complaints">
            <p>
              Please tell us first at <PrivacyEmail />, so we can try to put it right. You don&apos;t have to: you can
              complain to the Nigeria Data Protection Commission at any time, at <A href="https://ndpc.gov.ng/contact/">ndpc.gov.ng/contact</A> or{" "}
              <A href="mailto:info@ndpc.gov.ng">info@ndpc.gov.ng</A>.
            </p>
          </PolicySection>

          <PolicySection id="changes" title="Changes to this policy">
            <p>
              When we change this policy we&apos;ll update the date at the top. If a change affects how we use your data in
              an important way, we&apos;ll tell account holders by email or in Kowe before it starts, and ask again where we
              need your consent.
            </p>
          </PolicySection>

          <PolicySection id="contact" title="Contact us">
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[max-content_1fr]">
              <dt className="font-bold">Data Protection Officer</dt>
              <dd><Detail value={COMPANY.dpoName} label="Name" /></dd>
              <dt className="font-bold">Email</dt>
              <dd><PrivacyEmail /></dd>
              <dt className="font-bold">Post</dt>
              <dd>
                <Detail value={COMPANY.legalName} label="Registered company name" />,{" "}
                <Detail value={COMPANY.address} label="Registered address" />
              </dd>
            </dl>
            <p>
              <Link href="/" className="font-medium underline decoration-accent-1 decoration-2">
                Back to kowe.app
              </Link>
            </p>
          </PolicySection>
        </article>
      </div>
    </>
  );
}
