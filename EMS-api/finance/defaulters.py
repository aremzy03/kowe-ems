"""
Fees owed and reminders (admin + bursar).

GET  /api/finance/defaulters/?term=&class_level=&arm=&min_balance=&search=
     One row per invoice in the term with a balance, newest-owing first by
     class. Each row has the guardians and whether each can be reached.
POST /api/finance/defaulters/remind/
     {term, invoice_ids, channel: email|whatsapp|both, dry_run}
     Queues one message per reachable guardian per invoice per channel
     through the existing NotificationLog + Celery pipeline. ``dry_run``
     returns the same plan without queueing, for the confirm dialog.

Cooldown: a guardian is not reminded about the same invoice on the same
channel again within ``FEE_REMINDER_COOLDOWN_DAYS`` (default 7). Failed
deliveries do not count, so a failed reminder can be sent again. The
balance in the message is read when it is delivered, and a reminder for
an invoice paid off in the meantime is not sent.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Max, Prefetch, Q
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from config.search import student_search_q
from finance.models import FinanceAuditLog, Invoice, InvoiceLineItem, Payment
from finance.services import current_active_term, paid_amount_annotation
from memberships.permissions import IsAdminOrBursar

MAX_INVOICES_PER_SEND = 2000
CHANNELS = ('email', 'whatsapp')


def cooldown_days() -> int:
    return int(getattr(settings, 'FEE_REMINDER_COOLDOWN_DAYS', 7))


def _money(value) -> str:
    return str(Decimal(value).quantize(Decimal('0.01')))


def _person_name(user) -> str:
    return f'{user.first_name} {user.last_name}'.strip()


def _guardian_contacts(student_ids):
    """student_id → list of guardian dicts (name, phone, email, reachability)."""
    from academics.models import StudentGuardianLink

    out: dict = {}
    links = (
        StudentGuardianLink.objects.filter(student_id__in=student_ids)
        .select_related('guardian__user')
        .order_by('student_id', '-is_primary_contact', 'guardian__full_name')
    )
    for link in links:
        g = link.guardian
        user = g.user
        phone = (g.phone_number or '').strip()
        name = g.full_name.strip() or (_person_name(user) if user else '') or (
            user.email if user else 'Guardian'
        )
        out.setdefault(link.student_id, []).append(
            {
                'guardian_id': str(g.pk),
                'user_id': str(user.pk) if user else None,
                'name': name,
                'relationship': g.get_relationship_to_student_display(),
                'phone': phone,
                'email': user.email if user else '',
                'is_primary': link.is_primary_contact,
                # Messages go to parent accounts (NotificationLog.recipient).
                'can_email': user is not None,
                'can_whatsapp': user is not None and bool(phone),
            }
        )
    return out


def _last_reminders(invoice_ids):
    """invoice_id → latest reminder time (queued or sent, any guardian)."""
    from communications.models import NotificationLog

    rows = (
        NotificationLog.objects.filter(
            trigger_type=NotificationLog.TriggerType.FEE_REMINDER,
            related_object_id__in=invoice_ids,
        )
        .exclude(status=NotificationLog.Status.FAILED)
        .values('related_object_id')
        .annotate(last=Max('created_at'))
    )
    return {row['related_object_id']: row['last'] for row in rows}


def defaulter_rows(term, *, class_level_id=None, arm_id=None, min_balance=None, search=None):
    """Rows and totals for invoices with a balance in ``term``."""
    from academics.models import Enrollment

    invoices = (
        # Optional fees are never owed, so never a defaulter.
        Invoice.objects.filter(term=term, is_optional=False)
        .exclude(status=Invoice.Status.CANCELLED)
        .select_related('student')
        .prefetch_related(
            Prefetch(
                'line_items',
                queryset=InvoiceLineItem.objects.filter(
                    kind=InvoiceLineItem.Kind.FEE, removed_at__isnull=True,
                ).select_related('fee_structure'),
                to_attr='fee_lines',
            )
        )
        .annotate(
            amount_paid_total=paid_amount_annotation(),
            last_paid_at=Max(
                'payments__paid_at',
                filter=Q(payments__status=Payment.Status.SUCCESS),
            ),
        )
    )
    if search:
        term_q = search.strip()
        invoices = invoices.filter(student_search_q(term_q, prefix='student__'))

    enrollments = {
        e['student_id']: e
        for e in Enrollment.objects.filter(term=term).values(
            'student_id', 'class_level_id', 'class_level__name', 'arm_id', 'arm__name',
        )
    }

    picked = []
    for inv in invoices:
        balance = inv.total_amount - (inv.amount_paid_total or Decimal('0'))
        if balance <= 0:
            continue
        if min_balance is not None and balance < min_balance:
            continue
        enrollment = enrollments.get(inv.student_id)
        if class_level_id and (enrollment is None or str(enrollment['class_level_id']) != str(class_level_id)):
            continue
        if arm_id and (enrollment is None or str(enrollment['arm_id']) != str(arm_id)):
            continue
        picked.append((inv, balance, enrollment))

    guardians = _guardian_contacts([inv.student_id for inv, _b, _e in picked])
    reminded = _last_reminders([inv.pk for inv, _b, _e in picked])
    cooldown = timedelta(days=cooldown_days())

    rows = []
    by_class: OrderedDict = OrderedDict()
    total = Decimal('0')
    for inv, balance, enrollment in picked:
        student = inv.student
        class_name = (
            f'{enrollment["class_level__name"]} {enrollment["arm__name"]}'.strip()
            if enrollment
            else 'Not enrolled'
        )
        level_name = enrollment['class_level__name'] if enrollment else 'Not enrolled'
        g_list = guardians.get(student.pk, [])
        last = reminded.get(inv.pk)
        rows.append(
            {
                'invoice_id': str(inv.pk),
                'student_id': str(student.pk),
                'student_name': f'{student.first_name} {student.last_name}'.strip(),
                'admission_number': student.admission_number,
                'class_level_id': str(enrollment['class_level_id']) if enrollment else None,
                'class_level_name': level_name,
                'class_name': class_name,
                # Tells a student's invoices apart (class fees vs uniform, bus…).
                'fee_names': ', '.join(line.name for line in inv.fee_lines if line.name),
                'invoice_total': _money(inv.total_amount),
                'amount_paid': _money(inv.amount_paid_total or 0),
                'balance': _money(balance),
                'status': inv.status,
                'last_payment_at': inv.last_paid_at,
                'last_reminded_at': last,
                'reminder_available_at': (last + cooldown) if last else None,
                'guardians': g_list,
                'reachable': any(g['can_email'] or g['can_whatsapp'] for g in g_list),
            }
        )
        total += balance
        bucket = by_class.setdefault(
            level_name,
            {'class_level_name': level_name, 'student_ids': set(), 'balance': Decimal('0')},
        )
        # A student can owe on several invoices (class fees plus each
        # school-wide fee), so count people, not rows.
        bucket['student_ids'].add(student.pk)
        bucket['balance'] += balance

    rows.sort(key=lambda r: (r['class_name'] == 'Not enrolled', r['class_name'], -Decimal(r['balance'])))
    classes = sorted(by_class.values(), key=lambda b: (b['class_level_name'] == 'Not enrolled', b['class_level_name']))
    return {
        'results': rows,
        'by_class': [
            {
                'class_level_name': b['class_level_name'],
                'students': len(b['student_ids']),
                'balance': _money(b['balance']),
            }
            for b in classes
        ],
        'totals': {
            'students': len({r['student_id'] for r in rows}),
            'balance': _money(total),
            'unreachable': len({r['student_id'] for r in rows if not r['reachable']}),
        },
        'cooldown_days': cooldown_days(),
    }


def plan_reminders(invoices, channels):
    """
    What a send would do, without doing it.

    Returns ``(to_send, skipped)``: ``to_send`` is a list of
    ``(invoice, user, channel)``; ``skipped`` counts by reason.
    """
    from academics.models import StudentGuardianLink
    from communications.models import NotificationLog

    since = timezone.now() - timedelta(days=cooldown_days())
    invoice_ids = [inv.pk for inv in invoices]
    recent = set(
        NotificationLog.objects.filter(
            trigger_type=NotificationLog.TriggerType.FEE_REMINDER,
            related_object_id__in=invoice_ids,
            created_at__gte=since,
        )
        .exclude(status=NotificationLog.Status.FAILED)
        .values_list('related_object_id', 'recipient_id', 'channel')
    )
    links: dict = {}
    for link in StudentGuardianLink.objects.filter(
        student_id__in=[inv.student_id for inv in invoices],
    ).select_related('guardian__user'):
        links.setdefault(link.student_id, []).append(link.guardian)

    to_send = []
    skipped = {
        'paid': 0, 'no_guardian': 0, 'no_account': 0, 'no_phone': 0, 'cooldown': 0, 'opted_out': 0,
    }
    for inv in invoices:
        balance = inv.total_amount - (inv.amount_paid_total or Decimal('0'))
        if balance <= 0:
            skipped['paid'] += 1
            continue
        guardians = links.get(inv.student_id, [])
        if not guardians:
            skipped['no_guardian'] += 1
            continue
        seen_users = set()
        for guardian in guardians:
            user = guardian.user
            if user is None:
                skipped['no_account'] += 1
                continue
            if user.pk in seen_users:
                continue
            seen_users.add(user.pk)
            for channel in channels:
                if not (guardian.notify_whatsapp if channel == 'whatsapp' else guardian.notify_email):
                    skipped['opted_out'] += 1
                    continue
                if channel == 'whatsapp' and not (guardian.phone_number or '').strip():
                    skipped['no_phone'] += 1
                    continue
                if (inv.pk, user.pk, channel) in recent:
                    skipped['cooldown'] += 1
                    continue
                to_send.append((inv, user, channel))
    return to_send, skipped


def _parse_term(term_id):
    from academics.models import Term

    if term_id:
        try:
            return Term.objects.select_related('session').get(pk=term_id)
        except (Term.DoesNotExist, ValueError, DjangoValidationError):
            return None
    return current_active_term()


def _term_payload(term):
    return {'id': str(term.id), 'label': str(term), 'is_active': term.is_active}


def defaulters_from_request(request):
    """
    Parse the Fees owed filters and build the rows.

    Returns ``(term, data, None)`` or ``(None, None, error_response)``; shared
    by the list and its CSV export.
    """
    params = request.query_params
    term = _parse_term(params.get('term'))
    if term is None:
        return None, None, Response(
            {'detail': 'Choose a term. There is no active term set for the school.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    min_balance = None
    if params.get('min_balance'):
        try:
            min_balance = Decimal(params['min_balance'])
        except InvalidOperation:
            return None, None, Response(
                {'min_balance': ['Enter an amount in naira, e.g. 10000.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
    data = defaulter_rows(
        term,
        class_level_id=params.get('class_level') or None,
        arm_id=params.get('arm') or None,
        min_balance=min_balance,
        search=params.get('search') or None,
    )
    return term, data, None


class DefaultersView(APIView):
    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        term, data, error = defaulters_from_request(request)
        if error is not None:
            return error
        return Response({'term': _term_payload(term), **data})


class ReminderRequestSerializer(serializers.Serializer):
    term = serializers.UUIDField(required=False, allow_null=True)
    invoice_ids = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False, max_length=MAX_INVOICES_PER_SEND,
    )
    channel = serializers.ChoiceField(choices=('email', 'whatsapp', 'both'))
    dry_run = serializers.BooleanField(default=False)


class DefaulterRemindView(APIView):
    permission_classes = [IsAdminOrBursar]

    def post(self, request):
        from communications.email_service import EmailNotificationService
        from communications.whatsapp_service import WhatsAppNotificationService

        serializer = ReminderRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        term = _parse_term(data.get('term'))
        if term is None:
            return Response({'detail': 'Term not found.'}, status=status.HTTP_400_BAD_REQUEST)

        invoices = list(
            Invoice.objects.filter(term=term, pk__in=data['invoice_ids'], is_optional=False)
            .exclude(status=Invoice.Status.CANCELLED)
            .select_related('student')
            .annotate(amount_paid_total=paid_amount_annotation())
        )
        if len(invoices) != len(set(data['invoice_ids'])):
            return Response(
                {'detail': 'Some selected invoices are not in this term. Reload the list and try again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        channels = CHANNELS if data['channel'] == 'both' else (data['channel'],)
        to_send, skipped = plan_reminders(invoices, channels)
        summary = {
            'messages': len(to_send),
            'guardians': len({user.pk for _inv, user, _c in to_send}),
            'students': len({inv.student_id for inv, _u, _c in to_send}),
            'by_channel': {c: sum(1 for *_x, ch in to_send if ch == c) for c in channels},
            'skipped': skipped,
            'cooldown_days': cooldown_days(),
        }
        if data['dry_run']:
            return Response({'dry_run': True, **summary})

        if not to_send:
            if skipped['cooldown']:
                detail = (
                    'Nothing sent. Everyone you selected was already reminded in the last '
                    f'{cooldown_days()} days.'
                )
            else:
                detail = 'Nothing sent. None of the selected guardians can be reached.'
            return Response({'detail': detail, **summary}, status=status.HTTP_400_BAD_REQUEST)

        services = {'email': EmailNotificationService(), 'whatsapp': WhatsAppNotificationService()}
        with transaction.atomic():
            for inv, user, channel in to_send:
                services[channel].send_fee_reminder(inv, user)
            FinanceAuditLog.objects.create(
                action=FinanceAuditLog.Action.REMINDERS_SENT,
                actor=request.user,
                details={
                    'term': str(term.id),
                    'invoices': len(invoices),
                    'messages': summary['messages'],
                    'guardians': summary['guardians'],
                    'channel': data['channel'],
                    'skipped': skipped,
                },
            )
        return Response({'dry_run': False, **summary}, status=status.HTTP_201_CREATED)
