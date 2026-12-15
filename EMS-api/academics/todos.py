"""
Admin dashboard to-dos: setup gaps the school should fix this term.

``GET /api/academics/todos/`` (admin only) returns a short list of things
that are missing for the current term, each with a count and the admin page
that fixes it. An empty list means the term is fully set up.

Every check is a cheap aggregate query; nothing here is stored.
"""

from __future__ import annotations

from django.db.models import Exists, OuterRef
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import (
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Enrollment,
    SchoolProfile,
    Student,
    Term,
)
from memberships.permissions import IsSchoolAdmin

BLOCKER = 'blocker'  # something parents or staff will hit this term
WARNING = 'warning'  # should be fixed soon
INFO = 'info'  # nice to have, or waiting on someone else


def _todo(key, severity, title, detail, href, count=None, items=None):
    return {
        'key': key,
        'severity': severity,
        'title': title,
        'detail': detail,
        'href': href,
        'count': count,
        'items': items or [],
    }


def _plural(n, word, plural=None):
    return f'{n} {word if n == 1 else (plural or word + "s")}'


def _class_label(class_level_name, arm_name):
    return f'{class_level_name} {arm_name}'


def _enrolled_arms(term):
    """(class_level_id, arm_id) → label for arms with active students this term."""
    rows = (
        Enrollment.objects.filter(term=term, status=Enrollment.Status.ACTIVE)
        .values('class_level_id', 'arm_id', 'class_level__name', 'arm__name')
        .distinct()
        .order_by('class_level__order', 'class_level__name', 'arm__name')
    )
    return {
        (r['class_level_id'], r['arm_id']): _class_label(r['class_level__name'], r['arm__name'])
        for r in rows
    }


def _term_checks(term):
    todos = []
    arms = _enrolled_arms(term)

    # Students with no placement this term. Students whose latest placement
    # is withdrawn or graduated have left the school and are not counted.
    placed = Enrollment.objects.filter(student=OuterRef('pk'), term=term)
    left = Enrollment.objects.filter(
        student=OuterRef('pk'),
        status__in=[Enrollment.Status.WITHDRAWN, Enrollment.Status.GRADUATED],
    )
    unplaced = (
        Student.objects.annotate(placed=Exists(placed), left=Exists(left))
        .filter(placed=False, left=False)
        .count()
    )
    if unplaced:
        todos.append(_todo(
            'students_unplaced', WARNING,
            f'Place {_plural(unplaced, "student")} in a class',
            f'{"It is" if unplaced == 1 else "They are"} not in any class for '
            f'{term}, so {"it" if unplaced == 1 else "they"} will not get '
            'attendance, results or a bill.',
            '/admin/enrollment',
            count=unplaced,
        ))

    if not arms:
        todos.append(_todo(
            'no_enrollments', BLOCKER,
            'No students are in a class yet',
            f'Place students into classes for {term} to start attendance, '
            'results and billing.',
            '/admin/enrollment',
        ))
        return todos

    with_form_teacher = set(
        ClassTeacherAssignment.objects.filter(term=term).values_list('class_level_id', 'arm_id')
    )
    no_form_teacher = [label for key, label in arms.items() if key not in with_form_teacher]
    if no_form_teacher:
        n = len(no_form_teacher)
        todos.append(_todo(
            'no_form_teacher', BLOCKER,
            f'Assign a form teacher to {_plural(n, "class", "classes")}',
            'Nobody can take attendance in these classes, and report cards '
            'will have no form teacher.',
            '/admin/assignments',
            count=n, items=no_form_teacher,
        ))

    with_subjects = set(
        ClassSubjectAssignment.objects.filter(term=term).values_list('class_level_id', 'arm_id')
    )
    no_subjects = [label for key, label in arms.items() if key not in with_subjects]
    if no_subjects:
        n = len(no_subjects)
        todos.append(_todo(
            'no_subject_teachers', BLOCKER,
            f'Assign subject teachers to {_plural(n, "class", "classes")}',
            'No teacher can enter marks for these classes yet.',
            '/admin/assignments',
            count=n, items=no_subjects,
        ))

    todos.extend(_results_checks(term, arms))
    todos.extend(_fee_checks(term, arms))
    return todos


def _results_checks(term, arms):
    from assessment.models import TermResultSummary

    summaries = TermResultSummary.objects.filter(term=term)
    computed, published = set(), set()
    enrolled = Enrollment.objects.filter(
        term=term,
        status=Enrollment.Status.ACTIVE,
        student_id__in=summaries.values('student_id'),
    ).values_list('class_level_id', 'arm_id', 'student_id')
    published_students = set(summaries.filter(is_published=True).values_list('student_id', flat=True))
    for class_level_id, arm_id, student_id in enrolled:
        computed.add((class_level_id, arm_id))
        if student_id in published_students:
            published.add((class_level_id, arm_id))
    waiting = [arms[k] for k in arms if k in computed and k not in published]
    if not waiting:
        return []
    n = len(waiting)
    return [_todo(
        'results_unpublished', WARNING,
        f'Publish results for {_plural(n, "class", "classes")}',
        'Results are worked out but parents cannot see them or download '
        'report cards until you publish.',
        '/admin/results',
        count=n, items=waiting,
    )]


def _fee_checks(term, arms):
    from finance.models import FeeStructure

    todos = []
    fees = FeeStructure.objects.filter(term=term)
    class_levels = {}
    for (class_level_id, _arm_id), label in arms.items():
        class_levels.setdefault(class_level_id, label.rsplit(' ', 1)[0])
    with_class_fees = set(
        fees.exclude(class_level__isnull=True).values_list('class_level_id', flat=True)
    )
    no_fees = [name for cid, name in class_levels.items() if cid not in with_class_fees]
    if no_fees:
        n = len(no_fees)
        todos.append(_todo(
            'no_class_fees', WARNING,
            f'Set fees for {_plural(n, "class", "classes")}',
            f'There are students in {"this class" if n == 1 else "these classes"} '
            f'but no class fees for {term}.',
            '/admin/fee-structures',
            count=n, items=no_fees,
        ))

    # Same rule as Generate: an active student with no line for a fee.
    from finance.adjustments import unbilled_fees

    unbilled = unbilled_fees(term)
    if unbilled:
        n = len(unbilled)
        todos.append(_todo(
            'students_unbilled', INFO,
            f'{_plural(n, "fee")} not billed to every student yet',
            f'Some students in {term} have not been billed for '
            f'{"this fee" if n == 1 else "these fees"}. Run Generate invoices to add '
            'them; students already billed are not billed twice.',
            '/admin/finance/invoices/generate',
            count=max(r['students'] for r in unbilled),
            items=[
                f"{r['name']}{' (' + r['class_level_name'] + ')' if r['class_level_name'] else ''}: "
                f"{_plural(r['students'], 'student')}"
                for r in unbilled
            ],
        ))

    from finance.models import FeeAdjustment

    waiting = FeeAdjustment.objects.filter(status=FeeAdjustment.Status.PROPOSED).count()
    if waiting:
        todos.append(_todo(
            'adjustments_waiting', WARNING,
            f'Approve or reject {_plural(waiting, "discount")}',
            'The bursar proposed discounts, scholarships or waivers. They are not '
            'on any bill until you approve them.',
            '/admin/finance/discounts',
            count=waiting,
        ))

    from finance.models import ReversalRequest

    reversals = ReversalRequest.objects.filter(status=ReversalRequest.Status.PENDING).count()
    if reversals:
        todos.append(_todo(
            'reversals_waiting', WARNING,
            f'Answer {_plural(reversals, "reversal request")}',
            'The bursar asked for receipts recorded in error to be reversed. '
            'Until you decide, the money still counts as paid.',
            '/admin/finance/payments#reversal-requests',
            count=reversals,
        ))

    from finance.overpayments import unresolved_overpaid_invoices

    overpaid = unresolved_overpaid_invoices()
    if overpaid:
        todos.append(_todo(
            'overpayments_unresolved', INFO,
            f'Carry over or refund {_plural(len(overpaid), "overpayment")}',
            'Some invoices were paid above their total. Move the extra to the '
            "student's next bill or record the refund.",
            '/admin/fees#overpaid',
            count=len(overpaid),
        ))
    return todos


def _school_checks():
    from finance.models import SchoolPaymentAccount

    todos = []
    account = SchoolPaymentAccount.objects.order_by('-is_active').first()
    if account is None:
        todos.append(_todo(
            'payment_account_missing', WARNING,
            'Add the school bank account',
            'Parents cannot pay fees online until the school has a '
            'payment account.',
            '/admin/payment-account',
        ))
    elif not account.is_active:
        todos.append(_todo(
            'payment_account_pending', INFO,
            'Bank account waiting for approval',
            'Kowe is checking the account name. Online payment starts once '
            'it is approved.',
            '/admin/payment-account',
        ))

    profile = SchoolProfile.load()
    missing = [
        label for label, filled in (
            ('logo', bool(profile.logo_key)),
            ('address', bool(profile.address.strip())),
            ('phone number', bool(profile.phone.strip())),
            ("principal's signature", bool(profile.signature_key)),
        ) if not filled
    ]
    if missing:
        todos.append(_todo(
            'school_profile_incomplete', INFO,
            'Finish the school profile',
            f'Missing: {", ".join(missing)}. These appear on report cards, '
            'receipts and emails to parents.',
            '/admin/school',
            count=len(missing), items=missing,
        ))
    return todos


_ORDER = {BLOCKER: 0, WARNING: 1, INFO: 2}


def build_todos():
    term = Term.objects.filter(is_active=True).select_related('session').first()
    todos = []
    if term is None:
        has_terms = Term.objects.exists()
        todos.append(_todo(
            'no_current_term', BLOCKER,
            'Set the current term' if has_terms else 'Create the school year',
            'Pick which term is running now. Attendance, results and fees '
            'all use it.' if has_terms else
            'Add a session and its terms to start using attendance, results '
            'and fees.',
            '/admin/academics',
        ))
    else:
        todos.extend(_term_checks(term))
    todos.extend(_school_checks())
    todos.sort(key=lambda t: _ORDER[t['severity']])
    return {
        'term': None if term is None else {'id': str(term.pk), 'name': str(term)},
        'results': todos,
    }


class AdminTodosView(APIView):
    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        return Response(build_todos())
