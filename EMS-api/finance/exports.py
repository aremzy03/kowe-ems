"""
CSV exports for finance lists (admin or bursar): invoices, payments and
fees owed. Each one reuses the list's own filters, so the file holds the
same rows as the page. Downloads are written to the finance log.
"""

from __future__ import annotations

from decimal import Decimal

from rest_framework.views import APIView

from academics.exports import csv_export, export_filename
from academics.models import DataExportLog, Enrollment
from finance.defaulters import defaulters_from_request
from finance.views import filtered_staff_invoices, filtered_staff_payments
from memberships.permissions import IsAdminOrBursar


CENTS = Decimal('0.01')


def _classes_for(pairs):
    """(student_id, term_id) → 'JSS1 A' from active placements."""
    student_ids = {s for s, _ in pairs}
    term_ids = {t for _, t in pairs}
    placements = Enrollment.objects.filter(
        student_id__in=student_ids,
        term_id__in=term_ids,
        status=Enrollment.Status.ACTIVE,
    ).values_list('student_id', 'term_id', 'class_level__name', 'arm__name')
    return {(s, t): f'{level} {arm}' for s, t, level, arm in placements}


def _param_filters(request, *names):
    return {name: request.query_params.get(name) for name in names}


class InvoiceExportView(APIView):
    """GET /api/finance/exports/invoices/?term=&class_level= — same rows as Invoices."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        qs, error = filtered_staff_invoices(request)
        if error is not None:
            return error
        invoices = list(qs.order_by('-created_at'))
        classes = _classes_for({(i.student_id, i.term_id) for i in invoices})
        rows = []
        for inv in invoices:
            paid = (inv.amount_paid_total or Decimal('0')).quantize(CENTS)
            balance = max(inv.total_amount - paid, Decimal('0.00'))
            rows.append([
                inv.created_at.date(),
                inv.student.admission_number,
                f'{inv.student.last_name}, {inv.student.first_name}',
                classes.get((inv.student_id, inv.term_id), ''),
                inv.term.session.name,
                inv.term.get_name_display(),
                '; '.join(li.name for li in inv.line_items.all() if li.removed_at is None),
                inv.total_amount,
                paid,
                balance,
                inv.get_status_display(),
            ])
        return csv_export(
            request=request,
            kind=DataExportLog.Kind.INVOICES,
            filename=export_filename('invoices'),
            header=[
                'Date', 'Admission number', 'Student', 'Class', 'Session', 'Term',
                'Fee items', 'Total (NGN)', 'Paid (NGN)', 'Balance (NGN)', 'Status',
            ],
            rows=rows,
            filters=_param_filters(request, 'term', 'class_level', 'balance'),
            finance_log=True,
        )


class PaymentExportView(APIView):
    """GET /api/finance/exports/payments/?term=&status=&invoice= — same rows as Payments."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        qs, error = filtered_staff_payments(request)
        if error is not None:
            return error
        payments = list(qs)
        classes = _classes_for({(p.invoice.student_id, p.invoice.term_id) for p in payments})
        rows = []
        for p in payments:
            student = p.invoice.student
            how = p.get_method_display() if p.method else p.get_gateway_display()
            recorder = p.recorded_by or p.initiated_by
            rows.append([
                p.paid_at or p.created_at,
                p.receipt_number or '',
                p.reference,
                student.admission_number,
                f'{student.last_name}, {student.first_name}',
                classes.get((student.pk, p.invoice.term_id), ''),
                str(p.invoice.term),
                p.amount,
                how,
                p.get_status_display(),
                recorder.email if recorder else '',
                p.notes,
                p.reversed_at,
                p.reversal_reason,
            ])
        return csv_export(
            request=request,
            kind=DataExportLog.Kind.PAYMENTS,
            filename=export_filename('payments', request.query_params.get('status')),
            header=[
                'Date', 'Receipt number', 'Reference', 'Admission number', 'Student',
                'Class', 'Term', 'Amount (NGN)', 'Method', 'Status', 'Recorded or paid by',
                'Notes', 'Reversed at', 'Reversal reason',
            ],
            rows=rows,
            filters=_param_filters(request, 'term', 'status', 'invoice'),
            finance_log=True,
        )


class FeesOwedExportView(APIView):
    """GET /api/finance/exports/owed/ — same filters and rows as Fees owed."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        term, data, error = defaulters_from_request(request)
        if error is not None:
            return error
        rows = []
        for r in data['results']:
            guardians = r['guardians']
            rows.append([
                r['admission_number'],
                r['student_name'],
                r['class_name'] or '',
                Decimal(r['invoice_total']),
                Decimal(r['amount_paid']),
                Decimal(r['balance']),
                r['last_payment_at'],
                r['last_reminded_at'],
                '; '.join(g['name'] for g in guardians if g['name']),
                '; '.join(g['phone'] for g in guardians if g['phone']),
                '; '.join(g['email'] for g in guardians if g['email']),
            ])
        return csv_export(
            request=request,
            kind=DataExportLog.Kind.FEES_OWED,
            filename=export_filename('fees-owed', str(term)),
            header=[
                'Admission number', 'Student', 'Class', 'Invoiced (NGN)', 'Paid (NGN)',
                'Balance (NGN)', 'Last payment', 'Last reminder', 'Guardians',
                'Guardian phones', 'Guardian emails',
            ],
            rows=rows,
            filters={
                'term': str(term.pk),
                **_param_filters(request, 'class_level', 'arm', 'min_balance', 'search'),
            },
            finance_log=True,
        )
