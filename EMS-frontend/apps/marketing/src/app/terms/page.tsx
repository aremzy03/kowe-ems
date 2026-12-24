import type { Metadata } from "next";
import { LegalPage } from "@/components/legal/LegalPage";
import { A, Detail, H3, List, PolicySection, PrivacyEmail, SupportEmail } from "@/components/legal/parts";
import { COMPANY, TERMS, TERMS_EFFECTIVE_DATE, TERMS_READY, TERMS_TODO } from "@/lib/company";

export const metadata: Metadata = {
  title: "Terms of Use — Kowe",
  description: "The agreement between Kowe and the schools, staff, parents and guardians who use it.",
  alternates: { canonical: "/terms" },
  robots: TERMS_READY ? undefined : { index: false, follow: false },
};

const CONTENTS = [
  { id: "summary", label: "In short" },
  { id: "agreement", label: "Who this is between" },
  { id: "accounts", label: "Your account" },
  { id: "schools", label: "If you run a school" },
  { id: "parents", label: "If you’re a parent" },
  { id: "rules", label: "What isn’t allowed" },
  { id: "payments", label: "Paying school fees" },
  { id: "charges", label: "What Kowe costs" },
  { id: "data", label: "Data and ownership" },
  { id: "service", label: "Keeping Kowe running" },
  { id: "ending", label: "Leaving or suspension" },
  { id: "liability", label: "If something goes wrong" },
  { id: "disputes", label: "Disputes and law" },
  { id: "changes", label: "Changes" },
  { id: "contact", label: "Contact us" },
];

/**
 * The Terms of Use. What they say about charges, payments, access and leaving
 * describes how the code works: when that changes, change this too.
 * TERMS_OF_USE.md at the repo root is a copy of this text: keep it in step.
 * Open choices, and what must be done before publishing, are in lib/company.ts.
 */
export default function TermsPage() {
  return (
    <LegalPage
      title="Terms of Use"
      name="agreement"
      ready={TERMS_READY}
      effectiveDate={TERMS_EFFECTIVE_DATE}
      todo={TERMS_TODO}
      contents={CONTENTS}
    >
      <PolicySection id="summary" title="In short">
        <p>This summary helps you find your way. The sections below are the agreement.</p>
        <List>
          <li>
            <strong>The school owns its records</strong> and is responsible for what it puts in Kowe.
          </li>
          <li>
            <strong>School fees are between the parent and the school.</strong> Kowe records them, and Paystack handles
            online payments.
          </li>
          <li>
            <strong>Kowe is free for now.</strong> If that changes, we tell schools at least 30 days before.
          </li>
          <li>
            <strong>A school can leave at any time</strong> and take its records with it.
          </li>
          <li>
            <strong>There is a limit to what we pay if something goes wrong.</strong> Please read that section.
          </li>
        </List>
      </PolicySection>

      <PolicySection id="agreement" title="Who this is between">
        <p>
          Kowe is run by <Detail value={COMPANY.legalName} label="Registered company name" />, registered in Nigeria with
          number <Detail value={COMPANY.registrationNumber} label="RC number" /> (&ldquo;we&rdquo; or
          &ldquo;Kowe&rdquo;).
        </p>
        <p>These terms apply to:</p>
        <List>
          <li>
            <strong>Schools.</strong> Whoever creates a school on Kowe, or asks us to, agrees for the school and confirms
            they are allowed to.
          </li>
          <li>
            <strong>People with an account:</strong> school staff, parents and guardians.
          </li>
          <li>
            <strong>Visitors</strong> to kowe.app.
          </li>
        </List>
        <p>
          If you don&apos;t agree, please don&apos;t use Kowe. If a school has signed a separate agreement with us, that
          agreement comes first where the two differ.
        </p>
      </PolicySection>

      <PolicySection id="accounts" title="Your account">
        <List>
          <li>You must be 18 or older to have an account.</li>
          <li>Give your real name and an email address that you control, and keep them up to date.</li>
          <li>
            Keep your password and sign-in codes to yourself, and don&apos;t share an account. School admins and bursars
            must use two-step sign-in.
          </li>
          <li>
            Tell your school and us straight away if you think someone else has used your account. You&apos;re not
            responsible for what they do after you tell us.
          </li>
          <li>The school decides who on its staff has access and what they can do. It can remove that access.</li>
        </List>
      </PolicySection>

      <PolicySection id="schools" title="If you run a school">
        <p>The school is responsible for:</p>
        <List>
          <li>
            <strong>Its records.</strong> Marks, attendance, fees and report cards are the school&apos;s own. Check them
            before you publish them. Kowe does the sums; it doesn&apos;t check that a mark is right.
          </li>
          <li>
            <strong>Having the right to use people&apos;s data.</strong> The school must have a lawful reason to give us
            the details of students, parents and staff, and must tell them. Where the law needs a parent&apos;s consent,
            the school gets it.
          </li>
          <li>
            <strong>Its staff.</strong> Give each person only the access they need, and remove it when they leave.
          </li>
          <li>
            <strong>Linking codes.</strong> Give a student&apos;s code only to that student&apos;s parent or guardian.
            Anyone with the code can see that student&apos;s results and fees.
          </li>
          <li>
            <strong>Its messages.</strong> Send only messages about the school, to people who should get them.
          </li>
          <li>
            <strong>Its bank account.</strong> It must belong to the school, and the details must be right.
            We check it before online payments start.
          </li>
        </List>
        <p>
          The school&apos;s web address, such as yourschool.kowe.app, stays the same once it&apos;s chosen. Ask us if you
          need to change it. We may refuse or take back an address that copies another school&apos;s name.
        </p>
      </PolicySection>

      <PolicySection id="parents" title="If you’re a parent or guardian">
        <List>
          <li>Use a linking code only for a child you are the parent or guardian of.</li>
          <li>
            Results, attendance and fees come from the school. If something looks wrong, ask the school. We can&apos;t
            change a school&apos;s records.
          </li>
          <li>The school decides what you can see and when, for example when results are published.</li>
          <li>You don&apos;t pay us for your account.</li>
        </List>
      </PolicySection>

      <PolicySection id="rules" title="What isn’t allowed">
        <p>Don&apos;t:</p>
        <List>
          <li>Look at, copy or share records you have no right to see.</li>
          <li>Enter false records, or make or change a report card, receipt or transcript to deceive someone.</li>
          <li>Pretend to be another person or school.</li>
          <li>Use Kowe to harass anyone, send spam, or break the law.</li>
          <li>Try to get around security, overload Kowe, or put harmful software in it.</li>
          <li>Collect data from Kowe with automated tools, or copy or resell Kowe itself.</li>
        </List>
        <p>
          If you find a security problem, tell us at <SupportEmail /> and give us time to fix it before telling others.
        </p>
      </PolicySection>

      <PolicySection id="payments" title="Paying school fees">
        <List>
          <li>
            <strong>Fees are owed to the school, not to us.</strong> The school sets the amounts, the discounts and the
            dates.
          </li>
          <li>
            <strong>Paystack handles online payments</strong> under its own terms, and pays the school&apos;s share to the
            school&apos;s bank account. We never hold a parent&apos;s card details.
          </li>
          <li>
            <strong>A payment counts once Paystack confirms it.</strong> If you were charged and the invoice still shows
            as unpaid, contact the school or us with your payment reference.
          </li>
          <li>
            <strong>Refunds are for the school to decide and pay,</strong> following the law and its own rules. If a
            mistake of ours caused a wrong charge, we&apos;ll put it right.
          </li>
          <li>
            <strong>Cash and transfers</strong> are paid straight to the school. The receipt in Kowe is the school&apos;s
            record of them.
          </li>
        </List>
      </PolicySection>

      <PolicySection id="charges" title="What Kowe costs">
        <p>
          <strong>Kowe is free for now.</strong> We don&apos;t charge schools to use it, and we don&apos;t take a share of
          school fees.
        </p>
        <List>
          <li>
            <strong>Paystack charges its own fee</strong> on each online payment. It comes out of what the school receives.
            Parents pay the invoice amount and nothing on top.
          </li>
          <li>
            <strong>Cash and bank transfers</strong> recorded in Kowe have no fee.
          </li>
        </List>
        <p>
          <strong>This will change later.</strong> We expect to charge schools, either by subscription or with a charge on
          online payments. We&apos;ll tell each school the price at least 30 days before it starts. A school that
          doesn&apos;t accept it can leave before then and owe nothing. We won&apos;t charge for time or payments before that
          date.
        </p>
      </PolicySection>

      <PolicySection id="data" title="Data and ownership">
        <H3>The school&apos;s records</H3>
        <p>
          They belong to the school. We use them only to run Kowe for the school, as the{" "}
          <A href="/privacy">Privacy Policy</A> explains. For these records, we:
        </p>
        <List>
          <li>follow the school&apos;s instructions, and keep the records confidential and secure</li>
          <li>use only providers we have an agreement with, and tell schools when we add one that handles their records</li>
          <li>help the school answer people who ask to see, correct or delete their data</li>
          <li>tell the school without delay if its records are involved in a data breach</li>
        </List>
        <p>
          Nigerian law also needs a data processing agreement between the school and us. It adds to these terms, and comes
          first on data protection.
        </p>
        <H3>Kowe itself</H3>
        <p>
          The software, design, name and logo are ours. You may use them only as part of using Kowe. If you send us an
          idea, we may use it without paying for it.
        </p>
      </PolicySection>

      <PolicySection id="service" title="Keeping Kowe running">
        <p>
          We work to keep Kowe available, secure and backed up, but we can&apos;t promise it will never stop or have a
          fault. It depends on others too, such as internet providers, Paystack, WhatsApp and email services, so a message
          or payment can be late.
        </p>
        <p>
          We may change or remove features. If we plan to remove something schools rely on, we&apos;ll tell them at least 30
          days before, unless the law or a security problem means we must act sooner.
        </p>
        <p>Keep your own copy of records you can&apos;t do without. Admins can export student, result and fee records.</p>
      </PolicySection>

      <PolicySection id="ending" title="Leaving or suspension">
        <H3>If you want to leave</H3>
        <List>
          <li>
            <strong>A school</strong> can leave at any time by writing to <SupportEmail />. Export your records first,
            including your payment records, which you may have to keep by law; we can help. We agree a date with you, at
            most 90 days away, and then delete everything. We keep only our own list of the school&apos;s online payments:
            reference, amount and date.
          </li>
          <li>
            <strong>A parent</strong> can delete their account at any time, in Account. The school keeps its own records.
          </li>
          <li>
            <strong>Staff</strong> accounts are managed by the school. To leave, ask a school admin to delete yours.
          </li>
        </List>
        <H3>If we suspend or close an account or school</H3>
        <p>
          We may do this if these terms are seriously or repeatedly broken, if a school doesn&apos;t pay what it owes us, if
          the law requires it, or to stop harm to other people.
        </p>
        <p>
          We&apos;ll say why and give 30 days to put it right, unless waiting would cause harm or break the law. While a
          school is suspended, its staff and parents can&apos;t sign in. It can still ask us for a copy of its records, and
          can ask us to look at the decision again.
        </p>
        <p>
          If we close Kowe altogether, we&apos;ll give schools at least 90 days to export their records.
        </p>
      </PolicySection>

      <PolicySection id="liability" title="If something goes wrong">
        <p>
          <strong>Nothing here takes away a right the law gives you,</strong> including under the Federal Competition and
          Consumer Protection Act 2018 and the Nigeria Data Protection Act 2023. Nothing limits what we owe for fraud, or for
          death or injury caused by our negligence.
        </p>
        <p>Apart from that:</p>
        <List>
          <li>
            We are responsible for loss that we cause by breaking these terms or not taking reasonable care, if it could
            have been expected.
          </li>
          <li>
            We are not responsible for a school&apos;s decisions or records, for fees owed between a parent and a school, or
            for faults at companies we don&apos;t control.
          </li>
          <li>
            We are not responsible for a school&apos;s lost profit or lost business.
          </li>
          <li>
            <strong>The most we pay a school</strong> for all its claims in any 12 months is{" "}
            <Detail value={TERMS.liabilityCap} label="Liability limit" />.
          </li>
        </List>
        <p>
          If someone makes a claim against us because a school used data it had no right to use, or broke these terms, the
          school covers our reasonable costs. We&apos;ll tell the school promptly and let it respond.
        </p>
        <p>
          Neither of us is responsible for a delay caused by something we couldn&apos;t reasonably control, such as a
          national network or power failure.
        </p>
      </PolicySection>

      <PolicySection id="disputes" title="Disputes and law">
        <p>
          Please write to <SupportEmail /> first. We&apos;ll reply within 14 days and try to settle it with you within 30.
        </p>
        <p>
          If that fails, the courts of <Detail value={TERMS.courtState} label="State" />, Nigeria, can decide it. Nigerian law
          applies to these terms. You can also complain to the Federal Competition and Consumer Protection Commission, or, about
          personal data, to the Nigeria Data Protection Commission.
        </p>
      </PolicySection>

      <PolicySection id="changes" title="Changes to these terms">
        <p>
          We&apos;ll post changes here with a new date. If a change matters to you, such as one about charges or your rights,
          we&apos;ll tell account holders by email or in Kowe at least 30 days before it starts. If you don&apos;t accept it, you
          can leave before then. Changes never apply to things that already happened.
        </p>
        <p>
          If a court finds one part of these terms invalid, the rest still applies. If we don&apos;t enforce something once, we
          can still enforce it later. If Kowe is sold or moves to another company, these terms move with it, and we&apos;ll tell
          you.
        </p>
      </PolicySection>

      <PolicySection id="contact" title="Contact us">
        <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[max-content_1fr]">
          <dt className="font-bold">Support and notices</dt>
          <dd><SupportEmail /></dd>
          <dt className="font-bold">Privacy</dt>
          <dd><PrivacyEmail /></dd>
          <dt className="font-bold">Post</dt>
          <dd>
            <Detail value={COMPANY.legalName} label="Registered company name" />,{" "}
            <Detail value={COMPANY.address} label="Registered address" />
          </dd>
        </dl>
      </PolicySection>
    </LegalPage>
  );
}
