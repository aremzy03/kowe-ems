"""
Everything about one student on one page (GET /api/academics/students/{id}/profile/).

Pulls from academics, assessment, attendance and finance so the admin does
not have to visit five screens. Read-only; every number comes from the same
services those screens use.
"""

from __future__ import annotations

from decimal import Decimal



def _money(value):
    value = value if value is not None else Decimal('0.00')
    return str(Decimal(value).quantize(Decimal('0.01')))


def build_student_profile(student):
    from academics.models import Enrollment, Term
    from academics.serializers import StudentDetailSerializer
    from assessment.models import TermResult, TermResultSummary
    from attendance.services import compute_term_attendance_summary
    from finance.models import Invoice, Payment
    from finance.serializers import InvoiceSerializer, PaymentSerializer
    from finance.services import paid_amount_annotation

    enrollments = list(
        Enrollment.objects.filter(student=student)
        .select_related('term', 'term__session', 'class_level', 'arm')
        .order_by('-term__start_date')
    )
    invoices = list(
        Invoice.objects.filter(student=student)
        .select_related('student', 'term', 'term__session')
        .prefetch_related('line_items__fee_structure')
        .annotate(amount_paid_total=paid_amount_annotation())
        .order_by('-term__start_date', '-created_at')
    )
    summaries = {
        s.term_id: s for s in TermResultSummary.objects.filter(student=student)
    }
    subject_counts = {}
    for term_id in TermResult.objects.filter(student=student).values_list('term_id', flat=True):
        subject_counts[term_id] = subject_counts.get(term_id, 0) + 1

    term_ids = {e.term_id for e in enrollments} | {i.term_id for i in invoices} | set(summaries)
    terms = list(
        Term.objects.filter(pk__in=term_ids).select_related('session').order_by('-start_date')
    )
    enrollment_by_term = {}
    for e in enrollments:
        enrollment_by_term.setdefault(e.term_id, e)

    term_rows = []
    for term in terms:
        enrollment = enrollment_by_term.get(term.pk)
        summary = summaries.get(term.pk)
        attendance = compute_term_attendance_summary(student=student, term=term).as_dict()
        term_rows.append(
            {
                'term': str(term.pk),
                'term_name': term.name,
                'session_name': term.session.name,
                'is_current': term.is_active,
                'class_name': enrollment.class_level.name if enrollment else None,
                'arm_name': enrollment.arm.name if enrollment else None,
                'enrollment_status': enrollment.status if enrollment else None,
                'results': (
                    {
                        'overall_average': str(summary.overall_average)
                        if summary.overall_average is not None else None,
                        'class_position': summary.class_position,
                        'subjects': subject_counts.get(term.pk, 0),
                        'is_published': summary.is_published,
                        'teacher_remark': summary.teacher_remark,
                        'admin_remark': summary.admin_remark,
                    }
                    if summary else None
                ),
                'attendance': {
                    'days_present': attendance.get('days_present'),
                    'days_absent': attendance.get('days_absent'),
                    'days_late': attendance.get('days_late'),
                    'days_excused': attendance.get('days_excused'),
                    'days_marked': attendance.get('days_marked'),
                    'total_school_days': attendance.get('total_school_days'),
                    'attendance_percentage': attendance.get('attendance_percentage'),
                },
            }
        )

    from finance.services import counted_amounts

    live = [i for i in invoices if i.status != 'cancelled']  # cancelled: listed, not counted
    # An optional fee counts only as far as it was paid.
    counted = [
        counted_amounts(total=i.total_amount, paid=i.amount_paid_total, is_optional=i.is_optional)
        for i in live
    ]
    invoiced = sum((billed for billed, _ in counted), Decimal('0.00'))
    paid = sum((i.amount_paid_total for i in live), Decimal('0.00'))
    outstanding = sum((owed for _, owed in counted), Decimal('0.00'))
    payments = (
        Payment.objects.filter(invoice__student=student)
        .select_related('invoice', 'invoice__student', 'invoice__term', 'invoice__term__session',
                        'initiated_by', 'recorded_by')
        .order_by('-created_at')[:25]
    )

    data = dict(StudentDetailSerializer(student).data)
    data['current_enrollment'] = next(
        (
            {
                'class_name': e.class_level.name,
                'arm_name': e.arm.name,
                'term_name': e.term.name,
                'session_name': e.term.session.name,
            }
            for e in enrollments
            if e.term.is_active and e.status == Enrollment.Status.ACTIVE
        ),
        None,
    )
    data['enrollments'] = [
        {
            'id': str(e.pk),
            'term': str(e.term_id),
            'term_name': e.term.name,
            'session_name': e.term.session.name,
            'class_name': e.class_level.name,
            'arm_name': e.arm.name,
            'status': e.status,
        }
        for e in enrollments
    ]
    data['terms'] = term_rows
    data['finance'] = {
        'invoiced_total': _money(invoiced),
        'paid_total': _money(paid),
        'outstanding_total': _money(outstanding),
        'invoices': InvoiceSerializer(invoices, many=True).data,
        'recent_payments': PaymentSerializer(payments, many=True).data,
    }
    return data
