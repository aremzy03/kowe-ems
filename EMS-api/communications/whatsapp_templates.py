"""
Utility templates to submit in WhatsApp Manager.

Proactive invoice, payment, and result messages are sent outside the
24-hour customer-service window, so Meta only accepts pre-approved
templates. Approval is a manual dashboard step. This module is the text
to submit. Do not create templates from the app.

Category is UTILITY (transactional), language ``en``. Names are what
``WhatsAppNotificationService`` sends.

The portal link is a URL button. Meta freezes the button's domain at
approval and allows one variable, at the end, but each school has its own
subdomain. So every button points at ``PORTAL_LINK_BASE`` and the variable
is ``{slug}.{page}`` (``testacademy.fees``). The kowe.app Worker
(EMS-frontend/apps/marketing/src/school-link.ts) redirects it to the
school's portal; its page names must match ``PORTAL_PAGE_*`` here. Dots
join the parts because they need no URL encoding and a slug cannot hold one.

The parent invite keeps its link in the body: it carries linking codes,
which must not pass through the Worker's request logs.

Meta rejects a body that starts or ends with a variable. Parameters
cannot be empty, and a result template has no score, position, or remark
variable. Line items are not a fixed list, so the invoice template
carries the total and the portal button; the itemised bill stays in email
and on /parent/fees.
"""

INVOICE_TEMPLATE_NAME = 'kowe_invoice_generated'
PAYMENT_TEMPLATE_NAME = 'kowe_payment_confirmed'
RESULT_TEMPLATE_NAME = 'kowe_result_published'
REMINDER_TEMPLATE_NAME = 'kowe_fee_reminder'
ANNOUNCEMENT_TEMPLATE_NAME = 'kowe_announcement'

TEMPLATE_LANGUAGE = 'en'
TEMPLATE_CATEGORY = 'UTILITY'
TEMPLATE_FOOTER = 'Kowe'

# Fixed in the approved templates. Changing it means re-approval.
PORTAL_LINK_BASE = 'https://kowe.app/go/'
PORTAL_PAGE_FEES = 'fees'
PORTAL_PAGE_PAY = 'pay'  # followed by the invoice id
PORTAL_PAGE_RESULTS = 'results'
PORTAL_PAGE_NOTICES = 'notices'

# {{n}} names, in order. The sender fills them in this order.
INVOICE_PARAMETERS = (
    'parent_name',
    'student_name',
    'term_label',
    'school_name',
    'amount_due',
)
PAYMENT_PARAMETERS = (
    'parent_name',
    'student_name',
    'term_label',
    'school_name',
    'amount_paid',
    'invoice_total',
)
RESULT_PARAMETERS = (
    'parent_name',
    'student_name',
    'term_label',
    'school_name',
)

REMINDER_PARAMETERS = (
    'parent_name',
    'student_name',
    'term_label',
    'school_name',
    'balance_due',
)

ANNOUNCEMENT_PARAMETERS = (
    'parent_name',
    'school_name',
    'title',
    'message',
)

INVOICE_BODY = (
    'Hello {{1}}, a new invoice is ready for {{2}} for {{3}} at {{4}}. '
    'Amount due: {{5}}. Tap the button below to review the invoice and pay '
    'in the parent portal. This is a fee notice from your school.'
)
PAYMENT_BODY = (
    'Hello {{1}}, we received a payment for {{2}} for {{3}} at {{4}}. '
    'Amount paid: {{5}}. Invoice total: {{6}}. Tap the button below to see '
    'it in the parent portal. This is a payment receipt from your school.'
)
RESULT_BODY = (
    'Hello {{1}}, results for {{2}} for {{3}} at {{4}} are now available. '
    'Tap the button below to view the full report in the parent portal. '
    'Scores are not included in this message.'
)

REMINDER_BODY = (
    'Hello {{1}}, this is a reminder that {{2}} has an outstanding fee '
    'balance for {{3}} at {{4}}. Balance due: {{5}}. Tap the button below to '
    'review the invoice and pay in the parent portal. Please ignore this if '
    'you have already paid.'
)

# Meta does not allow free text outside a template, so the school's message
# travels as parameter {{4}} (whitespace collapsed, cut at 1,024 characters).
ANNOUNCEMENT_BODY = (
    'Hello {{1}}, {{2}} has a notice for parents: *{{3}}* {{4}} '
    'Tap the button below to read all school notices in the parent portal. '
    'This message is from your school.'
)

ANNOUNCEMENT_EXAMPLE = (
    'Chinedu',
    'Test Academy',
    'Resumption date',
    'School resumes on Monday 12 January at 7:30am. Pupils should come in full uniform.',
)

INVOICE_EXAMPLE = (
    'Chinedu',
    'Adaeze Okonkwo',
    '2026/2027 — 1st',
    'Test Academy',
    '₦157,500.50',
)
PAYMENT_EXAMPLE = (
    'Chinedu',
    'Adaeze Okonkwo',
    '2026/2027 — 1st',
    'Test Academy',
    '₦50,000.00',
    '₦157,500.50',
)
RESULT_EXAMPLE = (
    'Chinedu',
    'Adaeze Okonkwo',
    '2026/2027 — 1st',
    'Test Academy',
)


REMINDER_EXAMPLE = (
    'Chinedu',
    'Adaeze Okonkwo',
    '2026/2027 — 1st',
    'Test Academy',
    '₦45,000.00',
)


class WhatsAppTemplateDraft:
    """One Utility template, plus the exact JSON body to submit."""

    def __init__(
        self, name, body, parameter_names, example,
        button_text=None, button_example=None,
    ):
        self.name = name
        self.language = TEMPLATE_LANGUAGE
        self.category = TEMPLATE_CATEGORY
        self.body = body
        self.footer = TEMPLATE_FOOTER
        self.parameter_names = parameter_names
        self.example = example
        # URL button to PORTAL_LINK_BASE + suffix. None means no button.
        self.button_text = button_text
        self.button_example = button_example

    def submission(self):
        """POST body for ``/{WABA_ID}/message_templates``."""
        components = [
            {
                'type': 'BODY',
                'text': self.body,
                'example': {'body_text': [list(self.example)]},
            },
            {'type': 'FOOTER', 'text': self.footer},
        ]
        if self.button_text:
            components.append({
                'type': 'BUTTONS',
                'buttons': [{
                    'type': 'URL',
                    'text': self.button_text,
                    'url': PORTAL_LINK_BASE + '{{1}}',
                    'example': [self.button_example],
                }],
            })
        return {
            'name': self.name,
            'language': self.language,
            'category': self.category,
            'components': components,
        }

    def preview(self, parameters, button_suffix=None):
        """Message as the parent sees it. For the console backend and tests."""
        text = self.body
        for index, value in enumerate(parameters, start=1):
            text = text.replace('{{%d}}' % index, str(value))
        if self.button_text and button_suffix:
            text += '\n[%s] %s%s' % (
                self.button_text, PORTAL_LINK_BASE, button_suffix,
            )
        return text


INVOICE_TEMPLATE = WhatsAppTemplateDraft(
    INVOICE_TEMPLATE_NAME, INVOICE_BODY, INVOICE_PARAMETERS, INVOICE_EXAMPLE,
    button_text='View invoice', button_example='testacademy.fees',
)
PAYMENT_TEMPLATE = WhatsAppTemplateDraft(
    PAYMENT_TEMPLATE_NAME, PAYMENT_BODY, PAYMENT_PARAMETERS, PAYMENT_EXAMPLE,
    button_text='View payment', button_example='testacademy.fees',
)
RESULT_TEMPLATE = WhatsAppTemplateDraft(
    RESULT_TEMPLATE_NAME, RESULT_BODY, RESULT_PARAMETERS, RESULT_EXAMPLE,
    button_text='View results', button_example='testacademy.results',
)

REMINDER_TEMPLATE = WhatsAppTemplateDraft(
    REMINDER_TEMPLATE_NAME, REMINDER_BODY, REMINDER_PARAMETERS, REMINDER_EXAMPLE,
    button_text='Pay fees',
    button_example='testacademy.pay.0b0f6a52-6f0e-4c39-9a55-3d1c2f7e8a10',
)

ANNOUNCEMENT_TEMPLATE = WhatsAppTemplateDraft(
    ANNOUNCEMENT_TEMPLATE_NAME, ANNOUNCEMENT_BODY, ANNOUNCEMENT_PARAMETERS,
    ANNOUNCEMENT_EXAMPLE,
    button_text='Read notice', button_example='testacademy.notices',
)

# Parent invite (EMS-Onboarding-Playbook.md, D10). Sent before the parent has
# an account. {{3}} names every child on one line; Meta rejects newlines
# inside a parameter. The linking codes travel only in the link, which fills
# them in at sign-up: with codes and an expiry in the text, Meta rejected the
# template as an authentication (one-time passcode) message. That one was
# named kowe_parent_invite, hence v2.
PARENT_INVITE_TEMPLATE_NAME = 'kowe_parent_invite_v2'
PARENT_INVITE_PARAMETERS = (
    'parent_name',
    'school_name',
    'children',
    'signup_url',
)
PARENT_INVITE_BODY = (
    'Hello {{1}}, {{2}} has you listed as a parent or guardian of {{3}}. '
    'Please finish setting up your parent account to see fees, results and '
    'school notices: {{4}} If the link has stopped working, please ask the '
    'school for a new one.'
)
PARENT_INVITE_EXAMPLE = (
    'Ngozi Okafor',
    'Test Academy',
    'Adaeze Okafor (JSS1 A), Tunde Okafor (Primary 4 B)',
    'https://testacademy.example.com/parents/signup?codes=K7P2QX9M,4HD8LQ2W',
)
PARENT_INVITE_TEMPLATE = WhatsAppTemplateDraft(
    PARENT_INVITE_TEMPLATE_NAME, PARENT_INVITE_BODY, PARENT_INVITE_PARAMETERS,
    PARENT_INVITE_EXAMPLE,
)

TEMPLATES = (
    INVOICE_TEMPLATE, PAYMENT_TEMPLATE, RESULT_TEMPLATE, REMINDER_TEMPLATE,
    ANNOUNCEMENT_TEMPLATE, PARENT_INVITE_TEMPLATE,
)


def draft_text():
    """Plain-text copy of the templates, for Meta approval."""
    blocks = []
    for template in TEMPLATES:
        variables = '\n'.join(
            '  {{%d}} %s — example: %s' % (index, name, sample)
            for index, (name, sample) in enumerate(
                zip(template.parameter_names, template.example),
                start=1,
            )
        )
        button = ''
        if template.button_text:
            button = (
                '\nButton: Visit website (URL)\n'
                '  Text: %s\n'
                '  URL type: Dynamic\n'
                '  URL: %s{{1}}\n'
                '  {{1}} example: %s\n'
                '  Full example URL: %s%s' % (
                    template.button_text,
                    PORTAL_LINK_BASE,
                    template.button_example,
                    PORTAL_LINK_BASE,
                    template.button_example,
                )
            )
        blocks.append(
            'Name: %s\nLanguage: %s\nCategory: %s\nBody:\n%s\n'
            'Footer: %s\nVariables:\n%s%s' % (
                template.name,
                template.language,
                template.category,
                template.body,
                template.footer,
                variables,
                button,
            )
        )
    return '\n\n'.join(blocks)
