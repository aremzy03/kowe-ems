"""
Parent invites: send each parent their children's linking codes.

Flow (EMS-Onboarding-Playbook.md, D5–D7, D10):

1. ``plan_invites()`` looks at students in a class this term whose parent
   hasn't signed up, picks each one's contact, and groups them so a parent
   with three children gets one message. It writes nothing.
2. ``queue_invites(plan['groups'], sent_by)`` makes the codes good for
   sending (``prepare_codes``), writes one ``ParentInvite`` row per student
   (rows of one message share a ``batch``) and queues
   ``send_parent_invite`` after commit.
3. ``deliver_batch()`` (called by the Celery task) builds the message from
   the batch's students and their current codes and sends it by WhatsApp
   template or email.

Contacts are the school-held ``Guardian`` rows with no account yet
(``user`` is null); a student whose parent already has an account is left
out entirely.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import connection, transaction
from django.utils import timezone

from communications.exceptions import PermanentNotificationError
from config import analytics
from communications.models import ParentInvite

WHATSAPP = ParentInvite.Channel.WHATSAPP
EMAIL = ParentInvite.Channel.EMAIL
SEND_CHANNELS = (WHATSAPP, EMAIL)

# A code with less than this left is pushed out to the full expiry period
# before it is sent, so a parent doesn't get a code that dies in two days.
CODE_MIN_DAYS_LEFT = 14
# Send skips parents messaged this recently unless the admin asks to resend.
RECENT_HOURS = 24
# An invite counts as "invited" (setup checklist, summary) for this long.
INVITE_COUNTS_DAYS = 30
SIGNUP_PATH = '/parents/signup'


# --------------------------------------------------------------------------
# Who to invite
# --------------------------------------------------------------------------


def _current_term():
    from academics.models import Term

    return Term.objects.filter(is_active=True).select_related('session').first()


def class_labels(term, student_ids):
    """student_id → "JSS1 A" for the student's active class this term."""
    from academics.models import Enrollment

    rows = Enrollment.objects.filter(
        term=term, status=Enrollment.Status.ACTIVE, student_id__in=student_ids,
    ).values_list('student_id', 'class_level__name', 'arm__name')
    return {sid: f'{level} {arm}'.strip() for sid, level, arm in rows}


def linked_student_ids(student_ids):
    """Students who already have a parent with an account."""
    from academics.models import StudentGuardianLink

    return set(
        StudentGuardianLink.objects.filter(student_id__in=student_ids, guardian__user__isnull=False)
        .values_list('student_id', flat=True)
    )


def _student_name(student):
    return f'{student.first_name} {student.last_name}'.strip()


def _contact(student):
    """The school-held contact for a student: primary first, no account yet."""
    links = sorted(
        (link for link in student.guardian_links.all() if link.guardian.user_id is None),
        key=lambda link: not link.is_primary_contact,
    )
    return links[0].guardian if links else None


def _reach(contact, channels):
    """
    (channel, to) for the first channel this contact can be reached on, or
    (None, reason) when none works. WhatsApp is tried before email.
    """
    from communications.whatsapp_service import normalize_phone_e164

    problems = []
    if WHATSAPP in channels and contact.phone_number.strip():
        try:
            return WHATSAPP, normalize_phone_e164(contact.phone_number)
        except PermanentNotificationError:
            problems.append(f'phone number "{contact.phone_number}" is not valid')
    if EMAIL in channels and contact.email.strip():
        email = contact.email.strip().lower()
        try:
            validate_email(email)
            return EMAIL, email
        except ValidationError:
            problems.append(f'email "{contact.email}" is not valid')
    if problems:
        return None, '; '.join(problems).capitalize() + '.'
    wanted = ' or '.join('a phone number' if c == WHATSAPP else 'an email' for c in channels)
    return None, f'The contact has no {wanted}.'


def recently_invited_ids(student_ids, hours=RECENT_HOURS):
    """Students sent (or being sent) a WhatsApp/email invite in the last ``hours``."""
    since = timezone.now() - timedelta(hours=hours)
    return set(
        ParentInvite.objects.filter(
            student_id__in=student_ids,
            channel__in=SEND_CHANNELS,
            status__in=(ParentInvite.Status.QUEUED, ParentInvite.Status.SENT),
            created_at__gte=since,
        ).values_list('student_id', flat=True)
    )


def plan_invites(*, student_ids=None, class_arm_ids=None, channels=SEND_CHANNELS, skip_recent=False):
    """
    Who would get a message, grouped one message per parent. Writes nothing.

    ``student_ids`` / ``class_arm_ids`` narrow the students; by default every
    student in a class this term. Returns::

        {
          "term": {...} | None,
          "groups": [{channel, to, parent_name, guardian_ids, students: [...]}],
          "no_contact": [student...],   # need a printed slip
          "invalid": [{student..., reason}],
          "already_linked": n,
          "recently_invited": [student...],  # only with skip_recent
          "totals": {...},
        }

    ``skip_recent`` leaves out students sent an invite in the last
    ``RECENT_HOURS`` hours, so pressing Send twice doesn't message a parent
    twice; they are listed under ``recently_invited``.
    """
    from academics.models import Enrollment, Student

    channels = tuple(c for c in SEND_CHANNELS if c in channels)
    term = _current_term()
    empty = {
        'term': None, 'groups': [], 'no_contact': [], 'invalid': [], 'already_linked': 0,
        'recently_invited': [],
    }
    if term is None:
        return {**empty, 'totals': _totals(empty)}

    enrolled = Enrollment.objects.filter(term=term, status=Enrollment.Status.ACTIVE)
    if class_arm_ids:
        enrolled = enrolled.filter(arm_id__in=class_arm_ids)
    ids = set(enrolled.values_list('student_id', flat=True))
    if student_ids is not None:
        ids &= {uuid.UUID(str(s)) for s in student_ids}
    linked = linked_student_ids(ids)
    recent = recently_invited_ids(ids - linked) if skip_recent else set()
    labels = class_labels(term, ids)
    students = (
        Student.objects.filter(pk__in=ids - linked)
        .prefetch_related('guardian_links__guardian')
        .order_by('last_name', 'first_name')
    )

    groups, no_contact, invalid, recently = {}, [], [], []
    for student in students:
        row = {'id': str(student.pk), 'name': _student_name(student), 'class_name': labels.get(student.pk, '')}
        if student.pk in recent:
            recently.append(row)
            continue
        contact = _contact(student)
        if contact is None:
            no_contact.append(row)
            continue
        channel, to = _reach(contact, channels)
        if channel is None:
            invalid.append({**row, 'guardian_id': str(contact.pk), 'reason': to})
            continue
        group = groups.setdefault((channel, to), {
            'channel': channel,
            'to': to,
            'parent_name': '',
            'guardian_ids': [],
            'students': [],
        })
        group['parent_name'] = group['parent_name'] or contact.full_name.strip()
        if str(contact.pk) not in group['guardian_ids']:
            group['guardian_ids'].append(str(contact.pk))
        group['students'].append({**row, 'guardian_id': str(contact.pk)})

    plan = {
        'term': {'id': str(term.pk), 'name': str(term)},
        'groups': list(groups.values()),
        'no_contact': no_contact,
        'invalid': invalid,
        'already_linked': len(linked),
        'recently_invited': recently,
    }
    plan['totals'] = _totals(plan)
    return plan


def _totals(plan):
    groups = plan['groups']
    return {
        'messages': len(groups),
        'whatsapp': sum(1 for g in groups if g['channel'] == WHATSAPP),
        'email': sum(1 for g in groups if g['channel'] == EMAIL),
        'students': sum(len(g['students']) for g in groups),
        'no_contact': len(plan['no_contact']),
        'invalid': len(plan['invalid']),
        'already_linked': plan['already_linked'],
        'recently_invited': len(plan['recently_invited']),
    }


LINKED = 'linked'
INVITED = 'invited'
FAILED = 'failed'
NO_CONTACT = 'no_contact'
NOT_INVITED = 'not_invited'
STATUSES = (LINKED, INVITED, FAILED, NO_CONTACT, NOT_INVITED)


def invite_statuses(term):
    """
    student_id → (arm_id, class label, status) for every student in a class
    this term. Status, first match wins:

    linked       a parent with an account is linked
    invited      sent, queued or printed in the last INVITE_COUNTS_DAYS days
    failed       the latest WhatsApp/email invite failed
    no_contact   no school-held contact to send to (needs a slip)
    not_invited  has a contact, nothing sent yet
    """
    from academics.models import Enrollment, StudentGuardianLink

    rows = list(
        Enrollment.objects.filter(term=term, status=Enrollment.Status.ACTIVE)
        .values_list('student_id', 'arm_id', 'class_level__name', 'arm__name')
    )
    ids = [r[0] for r in rows]
    linked = linked_student_ids(ids)
    since = timezone.now() - timedelta(days=INVITE_COUNTS_DAYS)
    invited = set(
        ParentInvite.objects.filter(
            student_id__in=ids,
            created_at__gte=since,
            status__in=(ParentInvite.Status.QUEUED, ParentInvite.Status.SENT),
        ).values_list('student_id', flat=True)
    )
    failed = set()
    seen = set()
    for student_id, status in (
        ParentInvite.objects.filter(student_id__in=ids, channel__in=SEND_CHANNELS)
        .exclude(status=ParentInvite.Status.CANCELLED)
        .order_by('student_id', '-created_at')
        .values_list('student_id', 'status')
    ):
        if student_id in seen:
            continue
        seen.add(student_id)
        if status == ParentInvite.Status.FAILED:
            failed.add(student_id)
    with_contact = set(
        StudentGuardianLink.objects.filter(student_id__in=ids, guardian__user__isnull=True)
        .exclude(guardian__phone_number='', guardian__email='')
        .values_list('student_id', flat=True)
    )
    result = {}
    for student_id, arm_id, level, arm in rows:
        if student_id in linked:
            status = LINKED
        elif student_id in invited:
            status = INVITED
        elif student_id in failed:
            status = FAILED
        elif student_id not in with_contact:
            status = NO_CONTACT
        else:
            status = NOT_INVITED
        result[student_id] = (arm_id, f'{level} {arm}'.strip(), status)
    return result


# --------------------------------------------------------------------------
# Codes and links
# --------------------------------------------------------------------------


def prepare_codes(students):
    """
    student_id → a code that's good to send (D6).

    An expired code is retired and replaced; a code with less than
    ``CODE_MIN_DAYS_LEFT`` days left is extended to the full expiry period,
    so a code the parent may already have keeps working. A student with no
    unused code gets a new one. Callers pass only students whose parent has
    no account yet (a redeemed code means a linked parent).
    """
    from academics.models import StudentLinkingCode

    now = timezone.now()
    full = timedelta(days=getattr(settings, 'LINKING_CODE_EXPIRY_DAYS', 30))
    codes = {}
    # select_for_update needs a transaction; the slips view has none of its own.
    with transaction.atomic():
        for student in students:
            code = (
                StudentLinkingCode.objects.select_for_update()
                .filter(student=student, is_used=False)
                .order_by('-created_at')
                .first()
            )
            if code is None:
                code = student.generate_unused_linking_code()
            elif code.is_expired():
                StudentLinkingCode.objects.filter(student=student, is_used=False).update(
                    is_used=True, used_at=now,
                )
                code = student.generate_unused_linking_code()
            elif code.expires_at - now < timedelta(days=CODE_MIN_DAYS_LEFT):
                code.expires_at = now + full
                code.save(update_fields=['expires_at'])
            codes[student.pk] = code.code
    return codes


def signup_url(codes):
    from communications.email_service import school_link_context

    _name, origin = school_link_context()
    return f'{origin.rstrip("/")}{SIGNUP_PATH}?codes={",".join(codes)}'


def format_code(code):
    """K7P2QX9M → K7P2 QX9M, easier to read aloud or copy by hand."""
    return f'{code[:4]} {code[4:]}' if len(code) == 8 else code


# --------------------------------------------------------------------------
# Queue and deliver
# --------------------------------------------------------------------------


def queue_invites(groups, *, sent_by):
    """
    Write ParentInvite rows (one batch per group) and queue each batch after
    commit. ``groups`` must come from ``plan_invites`` in this request.
    Returns the batch ids.
    """
    from academics.models import Student
    from communications.whatsapp_schedule import reserve_pair_countdown

    batches = []
    with transaction.atomic():
        for group in groups:
            ids = [s['id'] for s in group['students']]
            students = list(Student.objects.filter(pk__in=ids))
            prepare_codes(students)
            batch = uuid.uuid4()
            guardian_by_student = {s['id']: s.get('guardian_id') for s in group['students']}
            ParentInvite.objects.bulk_create([
                ParentInvite(
                    batch=batch,
                    student=student,
                    guardian_id=guardian_by_student.get(str(student.pk)),
                    channel=group['channel'],
                    to=group['to'],
                    parent_name=group['parent_name'][:255],
                    sent_by=sent_by,
                )
                for student in students
            ])
            countdown = reserve_pair_countdown(group['to']) if group['channel'] == WHATSAPP else 0
            batches.append((batch, countdown))
        schema_name = connection.schema_name
        transaction.on_commit(lambda: _publish(batches, schema_name), robust=True)
        if groups:
            # One event per send the admin starts. Delivery outcomes are on
            # the invites page; each batch is one message to one parent.
            analytics.capture_actor_on_commit(
                'parent_invites_sent',
                actor=sent_by,
                properties={
                    'whatsapp_count': sum(1 for g in groups if g['channel'] == WHATSAPP),
                    'email_count': sum(1 for g in groups if g['channel'] == EMAIL),
                    'student_count': sum(len(g['students']) for g in groups),
                },
            )
    return [str(b) for b, _c in batches]


def _publish(batches, schema_name):
    from communications.tasks import send_parent_invite

    for batch, countdown in batches:
        if countdown and countdown > 0:
            send_parent_invite.apply_async(args=(str(batch), schema_name), countdown=countdown)
        else:
            send_parent_invite.delay(str(batch), schema_name)


def requeue_batch(batch):
    """Admin resend of a failed batch: the same rows go back to queued."""
    from communications.tasks import send_parent_invite

    with transaction.atomic():
        updated = ParentInvite.objects.filter(batch=batch, status=ParentInvite.Status.FAILED).update(
            status=ParentInvite.Status.QUEUED, error_message=None, sent_at=None,
        )
        if updated:
            schema_name = connection.schema_name
            transaction.on_commit(
                lambda: send_parent_invite.delay(str(batch), schema_name), robust=True,
            )
    return updated


def deliver_batch(batch):
    """
    Send one batch. Raises Permanent/TransientNotificationError for the task.

    Students whose parent signed up since the batch was queued are dropped
    (their rows become ``cancelled``); if none are left, nothing is sent.
    Returns the list of rows that were sent.
    """
    rows = list(
        ParentInvite.objects.filter(batch=batch, status=ParentInvite.Status.QUEUED)
        .select_related('student')
        .order_by('student__last_name', 'student__first_name')
    )
    if not rows:
        return []
    linked = linked_student_ids([r.student_id for r in rows])
    cancelled = [r for r in rows if r.student_id in linked]
    rows = [r for r in rows if r.student_id not in linked]
    with transaction.atomic():
        codes = prepare_codes([r.student for r in rows])
    if cancelled:
        ParentInvite.objects.filter(pk__in=[r.pk for r in cancelled]).update(
            status=ParentInvite.Status.CANCELLED,
            error_message='The parent signed up before this was sent.',
        )
    if not rows:
        return []

    first = rows[0]
    term = _current_term()
    labels = class_labels(term, [r.student_id for r in rows]) if term else {}
    children = [
        {
            'name': _student_name(r.student),
            'class_name': labels.get(r.student_id, ''),
            'code': codes[r.student_id],
            'code_display': format_code(codes[r.student_id]),
        }
        for r in rows
    ]
    link = signup_url([c['code'] for c in children])
    if first.channel == WHATSAPP:
        _send_whatsapp(first.to, first.parent_name, children, link)
    elif first.channel == EMAIL:
        _send_email(first.to, first.parent_name, children, link)
    else:
        raise PermanentNotificationError(f'Cannot send a {first.channel} invite.')
    return rows


def children_line(children):
    """One line for WhatsApp: "Ada Obi (JSS1 A): K7P2QX9M; Tunde Obi: 4HD8LQ2W"."""
    parts = []
    for child in children:
        who = f"{child['name']} ({child['class_name']})" if child['class_name'] else child['name']
        parts.append(f"{who}: {child['code']}")
    return '; '.join(parts)


def _send_whatsapp(to, parent_name, children, link):
    from communications.email_service import school_link_context
    from communications.whatsapp_service import _deliver, _pack
    from communications.whatsapp_templates import PARENT_INVITE_TEMPLATE

    school_name, _origin = school_link_context()
    parameters = _pack(parent_name or 'Parent', school_name, children_line(children), link)
    _deliver(to, PARENT_INVITE_TEMPLATE, parameters)


def render_invite_email(parent_name, children, link):
    from communications.email_service import (
        EmailNotificationService,
        school_contact_context,
        school_link_context,
    )

    school_name, _origin = school_link_context()
    context = {
        'school_name': school_name,
        **school_contact_context(),
        'greeting_name': parent_name,
        'children': children,
        'signup_url': link,
        'expiry_days': getattr(settings, 'LINKING_CODE_EXPIRY_DAYS', 30),
    }
    return EmailNotificationService()._render(
        f'Set up your parent account for {school_name}',
        'communications/email/parent_invite.txt',
        'communications/email/parent_invite.html',
        context,
    )


def _send_email(to, parent_name, children, link):
    from communications.email_service import _send_rendered

    _send_rendered(render_invite_email(parent_name, children, link), to)
