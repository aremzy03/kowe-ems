"""
Bursar reports (items 10e–10g).

* Collections by date range: money received between two dates, by day and
  method, with refunds paid out, for end-of-day reconciliation.
* A student's fee history across every term (bursars can't open the admin
  student profile).
* Arrears: what is still owed on invoices from terms before a given term.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.exports import csv_export, export_filename
from academics.models import DataExportLog
from finance.models import Invoice, OverpaymentResolution, Payment
from finance.services import counted_amounts, paid_amount_annotation
from memberships.permissions import IsAdminOrBursar

ZERO = Decimal('0.00')
MAX_RANGE_DAYS = 366
METHODS = ('cash', 'bank_transfer', 'paystack')
METHOD_LABELS = {'cash': 'Cash', 'bank_transfer': 'Bank transfer', 'paystack': 'Paystack'}


def _money(value):
    return serializers.DecimalField(max_digits=12, decimal_places=2).to_representation(value or ZERO)


def _person(user):
    if user is None:
        return None
    return user.get_full_name() or user.email


def _method_key(payment):
    return 'paystack' if payment.gateway == Payment.Gateway.PAYSTACK else payment.method


def _student_name(student):
    return f'{student.last_name}, {student.first_name}'


# ---------------------------------------------------------------------------
# 10e. Collections by date range
# ---------------------------------------------------------------------------


def collections_between(start, end):
    """Successful cash, transfer and Paystack payments with ``paid_at`` in [start, end]."""
    payments = list(
        Payment.objects.filter(
            status=Payment.Status.SUCCESS,
            gateway__in=[Payment.Gateway.MANUAL, Payment.Gateway.PAYSTACK],
            paid_at__date__gte=start,
            paid_at__date__lte=end,
        )
        .select_related('invoice__student', 'invoice__term__session', 'recorded_by')
        .order_by('paid_at')
    )
    totals = {m: ZERO for m in METHODS}
    days = defaultdict(lambda: {**{m: ZERO for m in METHODS}, 'count': 0})
    recorders = {}
    rows = []
    for p in payments:
        key = _method_key(p)
        day = timezone.localtime(p.paid_at).date()
        totals[key] += p.amount
        days[day][key] += p.amount
        days[day]['count'] += 1
        if p.gateway == Payment.Gateway.MANUAL:
            who = recorders.setdefault(p.recorded_by_id, {
                'name': _person(p.recorded_by), 'cash': ZERO, 'bank_transfer': ZERO, 'count': 0,
            })
            who[key] += p.amount
            who['count'] += 1
        rows.append({
            'id': str(p.pk),
            'invoice_id': str(p.invoice_id),
            'paid_at': p.paid_at,
            'receipt_number': p.receipt_number,
            'student_name': _student_name(p.invoice.student),
            'admission_number': p.invoice.student.admission_number,
            'term_name': str(p.invoice.term),
            'method': key,
            'method_label': METHOD_LABELS[key],
            'amount': p.amount,
            'recorded_by_name': _person(p.recorded_by),
            'reference': p.reference,
        })

    refunds = list(
        OverpaymentResolution.objects.filter(
            kind=OverpaymentResolution.Kind.REFUND,
            created_at__date__gte=start,
            created_at__date__lte=end,
        ).select_related('source_invoice__student', 'created_by').order_by('created_at')
    )
    refund_totals = {m: ZERO for m in METHODS}
    for r in refunds:
        refund_totals[r.refund_method] += r.amount

    return {
        'payments': payments,
        'rows': rows,
        'totals': totals,
        'days': days,
        'recorders': recorders,
        'refunds': refunds,
        'refund_totals': refund_totals,
    }


def _parse_range(request):
    today = timezone.localdate()
    raw_from = (request.query_params.get('from') or '').strip()
    raw_to = (request.query_params.get('to') or '').strip()
    start = parse_date(raw_from) if raw_from else today
    end = parse_date(raw_to) if raw_to else start
    if start is None or end is None:
        return None, None, 'Use dates like 2026-12-02.'
    if end < start:
        return None, None, 'The end date is before the start date.'
    if (end - start).days >= MAX_RANGE_DAYS:
        return None, None, 'Pick a range of a year or less.'
    return start, end, None


class CollectionsReportView(APIView):
    """
    GET /api/finance/reports/collections/?from=YYYY-MM-DD&to=YYYY-MM-DD[&export=csv]

    Defaults to today. Reversed receipts and carried-over credits are left
    out (credits are not new money); refunds paid out are listed so the
    cash box can be matched.
    """

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        start, end, error = _parse_range(request)
        if error:
            return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)
        data = collections_between(start, end)
        if request.query_params.get('export') == 'csv':
            return self._csv(request, start, end, data)

        totals = data['totals']
        refund_totals = data['refund_totals']
        day = start
        by_day = []
        while day <= end:
            if day in data['days']:
                row = data['days'][day]
                by_day.append({
                    'date': day.isoformat(),
                    **{m: _money(row[m]) for m in METHODS},
                    'total': _money(sum(row[m] for m in METHODS)),
                    'count': row['count'],
                })
            day += timedelta(days=1)
        return Response({
            'from': start.isoformat(),
            'to': end.isoformat(),
            'totals': {
                **{m: _money(totals[m]) for m in METHODS},
                'total': _money(sum(totals.values())),
                'count': len(data['rows']),
            },
            'refunds_total': {
                **{m: _money(refund_totals[m]) for m in METHODS},
                'total': _money(sum(refund_totals.values())),
            },
            'cash_in_hand': _money(totals['cash'] - refund_totals['cash']),
            'by_day': by_day,
            'by_recorder': [
                {
                    'name': who['name'],
                    'cash': _money(who['cash']),
                    'bank_transfer': _money(who['bank_transfer']),
                    'count': who['count'],
                }
                for who in sorted(data['recorders'].values(), key=lambda w: w['name'] or '')
            ],
            'payments': [
                {**row, 'amount': _money(row['amount'])} for row in data['rows']
            ],
            'refunds': [
                {
                    'id': str(r.pk),
                    'invoice_id': str(r.source_invoice_id),
                    'created_at': r.created_at,
                    'student_name': _student_name(r.source_invoice.student),
                    'method_label': r.get_refund_method_display(),
                    'amount': _money(r.amount),
                    'reference': r.refund_reference,
                    'reason': r.reason,
                    'recorded_by_name': _person(r.created_by),
                }
                for r in data['refunds']
            ],
        })

    def _csv(self, request, start, end, data):
        rows = [
            [
                timezone.localtime(row['paid_at']).strftime('%Y-%m-%d %H:%M'),
                row['receipt_number'] or '',
                row['admission_number'],
                row['student_name'],
                row['term_name'],
                row['method_label'],
                row['amount'],
                row['recorded_by_name'] or '',
                row['reference'],
            ]
            for row in data['rows']
        ]
        for r in data['refunds']:
            rows.append([
                timezone.localtime(r.created_at).strftime('%Y-%m-%d %H:%M'),
                '',
                r.source_invoice.student.admission_number,
                _student_name(r.source_invoice.student),
                '',
                f'Refund ({r.get_refund_method_display()})',
                -r.amount,
                _person(r.created_by) or '',
                r.refund_reference,
            ])
        return csv_export(
            request=request,
            kind=DataExportLog.Kind.COLLECTIONS,
            filename=export_filename(f'collections-{start.isoformat()}-to-{end.isoformat()}'),
            header=[
                'Paid at', 'Receipt', 'Admission number', 'Student', 'Term', 'Method',
                'Amount (NGN)', 'Recorded by', 'Reference',
            ],
            rows=rows,
            filters={'from': start.isoformat(), 'to': end.isoformat()},
            finance_log=True,
        )


# ---------------------------------------------------------------------------
# 10f. One student's fees across terms
# ---------------------------------------------------------------------------


def student_fee_history(student):
    from academics.models import Enrollment, StudentGuardianLink

    invoices = list(
        Invoice.objects.filter(student=student)
        .annotate(amount_paid_total=paid_amount_annotation())
        .select_related('term__session')
        .order_by('-term__start_date')
    )
    payments = list(
        Payment.objects.filter(invoice__student=student)
        .exclude(status=Payment.Status.PENDING, created_at__lt=timezone.now() - timedelta(days=30))
        .select_related('invoice__term__session', 'recorded_by')
        .order_by('-created_at')
    )
    placement = (
        Enrollment.objects.filter(student=student)
        .select_related('class_level', 'arm', 'term')
        .order_by('-term__start_date')
        .first()
    )
    guardians = (
        StudentGuardianLink.objects.filter(student=student)
        .select_related('guardian__user')
        .order_by('-is_primary_contact', 'guardian__full_name')
    )

    billed = paid = owed = credit = ZERO
    invoice_rows = []
    for inv in invoices:
        inv_paid = inv.amount_paid_total or ZERO
        cancelled = inv.status == Invoice.Status.CANCELLED
        counted, outstanding = counted_amounts(
            total=inv.total_amount, paid=inv_paid, is_optional=inv.is_optional,
        )
        outstanding = ZERO if cancelled else outstanding
        overpaid = ZERO if cancelled else max(inv_paid - inv.total_amount, ZERO)
        if not cancelled:
            billed += counted
            paid += inv_paid
            owed += outstanding
            credit += overpaid
        invoice_rows.append({
            'id': str(inv.pk),
            'term_id': str(inv.term_id),
            'term_name': str(inv.term),
            'total_amount': _money(inv.total_amount),
            'amount_paid': _money(inv_paid),
            'outstanding_amount': _money(outstanding),
            'overpaid_amount': _money(overpaid),
            'status': inv.status,
            'status_label': inv.get_status_display(),
            'is_optional': inv.is_optional,
        })

    def guardian_row(link):
        g = link.guardian
        name = g.full_name or (_person(g.user) if g.user_id else '') or 'Guardian'
        return {
            'name': name,
            'relationship': g.get_relationship_to_student_display(),
            'phone_number': g.phone_number,
            'has_account': g.user_id is not None,
            'is_primary_contact': link.is_primary_contact,
        }

    return {
        'student': {
            'id': str(student.pk),
            'name': _student_name(student),
            'admission_number': student.admission_number,
            'class_name': (
                f'{placement.class_level.name} {placement.arm.name if placement.arm_id else ""}'.strip()
                if placement else None
            ),
            'class_term_name': str(placement.term) if placement else None,
        },
        'guardians': [guardian_row(link) for link in guardians],
        'totals': {
            'billed': _money(billed),
            'paid': _money(paid),
            'outstanding': _money(owed),
            'credit': _money(credit),
        },
        'invoices': invoice_rows,
        'payments': [
            {
                'id': str(p.pk),
                'invoice_id': str(p.invoice_id),
                'term_name': str(p.invoice.term),
                'amount': _money(p.amount),
                'status': p.status,
                'gateway': p.gateway,
                'method': p.method,
                'receipt_number': p.receipt_number,
                'recorded_by_name': _person(p.recorded_by),
                'paid_at': p.paid_at,
                'created_at': p.created_at,
            }
            for p in payments
        ],
    }


class StudentFeeHistoryView(APIView):
    """GET /api/finance/students/{id}/fees/ — admin or bursar. Finance only, no grades."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request, pk):
        from academics.models import Student

        try:
            # A deleted student's payment records can still be opened.
            student = Student.all_students.get(pk=pk)
        except (Student.DoesNotExist, ValueError, DjangoValidationError):
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(student_fee_history(student))


# ---------------------------------------------------------------------------
# 10g. Arrears from earlier terms
# ---------------------------------------------------------------------------


def arrears_before(term):
    """Outstanding balances on invoices of terms that started before ``term``."""
    invoices = (
        Invoice.objects.filter(term__start_date__lt=term.start_date, is_optional=False)
        .exclude(status__in=[Invoice.Status.CANCELLED, Invoice.Status.PAID])
        .annotate(amount_paid_total=paid_amount_annotation())
        .select_related('term__session')
    )
    by_term = {}
    students = set()
    total = ZERO
    for inv in invoices:
        owed = inv.total_amount - (inv.amount_paid_total or ZERO)
        if owed <= 0:
            continue
        total += owed
        students.add(inv.student_id)
        row = by_term.setdefault(inv.term_id, {
            'term_id': str(inv.term_id),
            'term_name': str(inv.term),
            'start_date': inv.term.start_date,
            'outstanding': ZERO,
            'invoice_count': 0,
        })
        row['outstanding'] += owed
        row['invoice_count'] += 1
    rows = sorted(by_term.values(), key=lambda r: r['start_date'], reverse=True)
    return {
        'outstanding_total': total,
        'invoice_count': sum(r['invoice_count'] for r in rows),
        'student_count': len(students),
        'by_term': rows,
    }


class ArrearsView(APIView):
    """GET /api/finance/dashboard/arrears/?term= — owed on earlier terms (default: before the current term)."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        from academics.models import Term

        from finance.services import current_active_term

        term_id = (request.query_params.get('term') or '').strip()
        try:
            term = Term.objects.get(pk=term_id) if term_id else current_active_term()
        except (Term.DoesNotExist, ValueError, DjangoValidationError):
            return Response({'detail': 'Term not found.'}, status=status.HTTP_404_NOT_FOUND)
        if term is None:
            return Response({'outstanding_total': '0.00', 'invoice_count': 0, 'student_count': 0, 'by_term': []})
        data = arrears_before(term)
        return Response({
            'before_term': str(term),
            'outstanding_total': _money(data['outstanding_total']),
            'invoice_count': data['invoice_count'],
            'student_count': data['student_count'],
            'by_term': [
                {
                    'term_id': r['term_id'],
                    'term_name': r['term_name'],
                    'outstanding': _money(r['outstanding']),
                    'invoice_count': r['invoice_count'],
                }
                for r in data['by_term']
            ],
        })

