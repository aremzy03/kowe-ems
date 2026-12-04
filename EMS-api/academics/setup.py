"""
School onboarding: the six setup steps a new school works through.

``GET /api/academics/setup/`` (admin only) returns each step's state, worked
out from the school's data and the admin to-dos (``academics.todos``), so a
step is "done" because the work is done, not because a button was clicked.
Only two things are stored, on ``SchoolProfile``: which steps the admin
skipped, and when setup was finished.

States: ``done``, ``in_progress``, ``not_started``, ``waiting`` (on someone
outside the school, e.g. Paystack approving the account) and ``skipped``.
Steps after the school year are ``locked`` until there is a current term.
See EMS-Onboarding-Playbook.md, decisions D2 and D3.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import (
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Enrollment,
    SchoolProfile,
    Session,
    Student,
    Term,
)
from academics.todos import _plural, build_todos
from memberships.permissions import IsSchoolAdmin

DONE = 'done'
IN_PROGRESS = 'in_progress'
NOT_STARTED = 'not_started'
WAITING = 'waiting'
SKIPPED = 'skipped'

STEP_KEYS = ('profile', 'school_year', 'students', 'staff', 'fees', 'parents')
SKIPPABLE = frozenset({'profile', 'fees', 'parents'})
PROFILE_FIELDS = 4  # logo, address, phone number, principal's signature


def _step(key, title, state, summary, href, counts=None, locked=False):
    return {
        'key': key,
        'title': title,
        'state': state,
        'summary': summary,
        'href': href,
        'can_skip': key in SKIPPABLE,
        'locked': locked,
        'counts': counts or {},
    }


def _profile_step(todos):
    gap = todos.get('school_profile_incomplete')
    missing = gap['items'] if gap else []
    if not missing:
        return _step(
            'profile', 'School profile', DONE,
            'Logo, address, phone number and signature are in.', '/admin/school',
        )
    state = NOT_STARTED if len(missing) == PROFILE_FIELDS else IN_PROGRESS
    return _step(
        'profile', 'School profile', state,
        f'Missing: {", ".join(missing)}. These appear on report cards, receipts and emails.',
        '/admin/school', counts={'missing': len(missing)},
    )


def _school_year_step(term):
    title = 'School year and current term'
    if term is not None:
        return _step('school_year', title, DONE, f'{term} is the current term.', '/admin/academics')
    if Term.objects.exists():
        return _step(
            'school_year', title, IN_PROGRESS,
            'Pick which term is running now.', '/admin/academics',
        )
    session = Session.objects.order_by('-start_date').first()
    if session is not None:
        return _step(
            'school_year', title, IN_PROGRESS,
            f'Add the terms for {session.name}, then pick the current one.', '/admin/academics',
        )
    return _step(
        'school_year', title, NOT_STARTED,
        'Add this school year and its terms.', '/admin/academics',
    )


def _locked(key, title, href):
    return _step(key, title, NOT_STARTED, 'Set the current term first.', href, locked=True)


def _students_step(term, todos, enrolled):
    title = 'Students and parent contacts'
    students = Student.objects.count()
    unplaced = (todos.get('students_unplaced') or {}).get('count') or 0
    counts = {'students': students, 'enrolled': enrolled, 'unplaced': unplaced}
    if students == 0:
        return _step(
            'students', title, NOT_STARTED,
            'Import your students and their parent contacts from Excel or CSV. '
            'Classes in the file are created for you.',
            '/admin/students/import', counts,
        )
    if unplaced or not enrolled:
        need = unplaced or students
        return _step(
            'students', title, IN_PROGRESS,
            f'{_plural(students, "student")}, {need} still '
            f'need{"s" if need == 1 else ""} a class for {term}.',
            '/admin/enrollment', counts,
        )
    return _step(
        'students', title, DONE,
        f'{_plural(enrolled, "student")} in classes for {term}.', '/admin/students', counts,
    )


def _staff_step(term, todos, enrolled):
    from memberships.models import SchoolMembership, StaffInvite

    title = 'Staff and their classes'
    teachers = SchoolMembership.objects.filter(
        role=SchoolMembership.Role.TEACHER, is_active=True,
    ).count()
    invited = StaffInvite.objects.filter(
        role=StaffInvite.Role.TEACHER,
        status=StaffInvite.Status.PENDING,
        expires_at__gt=timezone.now(),
    ).count()
    no_form = (todos.get('no_form_teacher') or {}).get('count') or 0
    no_subjects = (todos.get('no_subject_teachers') or {}).get('count') or 0
    counts = {
        'teachers': teachers,
        'invited': invited,
        'classes_without_form_teacher': no_form,
        'classes_without_subject_teachers': no_subjects,
    }
    if teachers == 0 and invited == 0:
        return _step(
            'staff', title, NOT_STARTED,
            "Import your teachers and bursars with each teacher's form class and subjects.",
            '/admin/staff/import', counts,
        )
    gaps = []
    if no_form:
        gaps.append(f'{_plural(no_form, "class", "classes")} {"has" if no_form == 1 else "have"} no form teacher')
    if no_subjects:
        gaps.append(
            f'{_plural(no_subjects, "class", "classes")} {"has" if no_subjects == 1 else "have"} '
            'no subject teachers'
        )
    if invited:
        gaps.append(f'{_plural(invited, "invite")} not accepted yet')
    if not enrolled:
        gaps.append('place students in classes so teachers can be given them')
    if no_form or no_subjects or not enrolled:
        summary = f'{_plural(teachers, "teacher")} on staff. ' + '; '.join(gaps).capitalize() + '.'
        return _step('staff', title, IN_PROGRESS, summary, '/admin/assignments', counts)
    summary = f'{_plural(teachers, "teacher")} on staff and every class has its teachers.'
    if invited:
        summary += f' {_plural(invited, "invite")} still waiting.'
    return _step('staff', title, DONE, summary, '/admin/assignments', counts)


def _fees_step(term, todos):
    from finance.models import FeeStructure, SchoolPaymentAccount

    title = 'Fees and payment account'
    fees = FeeStructure.objects.filter(term=term).count()
    no_class_fees = (todos.get('no_class_fees') or {}).get('count') or 0
    account = SchoolPaymentAccount.objects.order_by('-is_active').first()
    counts = {'fees': fees, 'classes_without_fees': no_class_fees}
    fees_ok = fees > 0 and not no_class_fees
    if fees_ok and account is not None and account.is_active:
        return _step(
            'fees', title, DONE,
            f'{_plural(fees, "fee")} set for {term} and the payment account is active.',
            '/admin/fee-structures', counts,
        )
    if fees_ok and account is not None:
        return _step(
            'fees', title, WAITING,
            'Fees are set. Waiting on Paystack to approve the payment account.',
            '/admin/payment-account', counts,
        )
    if fees_ok:
        return _step(
            'fees', title, IN_PROGRESS,
            'Fees are set. Add the school bank account so parents can pay online.',
            '/admin/payment-account', counts,
        )
    if fees == 0 and account is None:
        return _step(
            'fees', title, NOT_STARTED,
            f'Set the fees for {term} and add the school bank account.',
            '/admin/fee-structures', counts,
        )
    gap = (
        f'{_plural(no_class_fees, "class", "classes")} {"has" if no_class_fees == 1 else "have"} no fees yet.'
        if no_class_fees else f'No fees set for {term} yet.'
    )
    return _step('fees', title, IN_PROGRESS, gap, '/admin/fee-structures', counts)


def _parents_step(term, enrolled_ids):
    """Done when every student has a parent signed up or was invited (sent or printed) recently."""
    from communications.parent_invites import FAILED, INVITED, LINKED, NO_CONTACT, invite_statuses

    title = 'Invite parents'
    href = '/admin/setup/parents'
    states = [state for _arm, _label, state in invite_statuses(term).values()]
    total = len(states)
    linked = states.count(LINKED)
    invited = states.count(INVITED)
    failed = states.count(FAILED)
    no_contact = states.count(NO_CONTACT)
    counts = {
        'students': total, 'linked': linked, 'invited': invited,
        'failed': failed, 'no_contact': no_contact,
    }
    if total == 0:
        return _step(
            'parents', title, NOT_STARTED,
            'Once students are in classes, send their parents a code to sign up.', href, counts,
        )
    if linked >= total:
        return _step('parents', title, DONE, 'Every student has a parent signed up.', href, counts)
    summary = f'{linked} of {_plural(total, "student")} {"has" if linked == 1 else "have"} a parent signed up'
    if invited:
        summary += f'; {invited} more {"was" if invited == 1 else "were"} invited'
    summary += '.'
    left = total - linked - invited
    if left == 0:
        return _step('parents', title, DONE, summary, href, counts)
    extra = []
    if failed:
        extra.append(f'{failed} failed')
    if no_contact:
        extra.append(f'{no_contact} need a printed slip')
    if extra:
        summary += ' ' + ', '.join(extra).capitalize() + '.'
    state = IN_PROGRESS if (linked or invited or failed) else NOT_STARTED
    return _step('parents', title, state, summary, href, counts)


def build_setup():
    profile = SchoolProfile.load()
    todo_data = build_todos()
    todos = {t['key']: t for t in todo_data['results']}
    term = Term.objects.filter(is_active=True).select_related('session').first()

    steps = [_profile_step(todos), _school_year_step(term)]
    if term is None:
        steps += [
            _locked('students', 'Students and parent contacts', '/admin/students/import'),
            _locked('staff', 'Staff and their classes', '/admin/staff/import'),
            _locked('fees', 'Fees and payment account', '/admin/fee-structures'),
            _locked('parents', 'Invite parents', '/admin/setup/parents'),
        ]
    else:
        enrolled_ids = list(
            Enrollment.objects.filter(term=term, status=Enrollment.Status.ACTIVE)
            .values_list('student_id', flat=True).distinct()
        )
        steps += [
            _students_step(term, todos, len(enrolled_ids)),
            _staff_step(term, todos, len(enrolled_ids)),
            _fees_step(term, todos),
            _parents_step(term, enrolled_ids),
        ]

    skipped = set(profile.setup_skipped or [])
    for step in steps:
        if step['key'] in skipped and step['can_skip'] and step['state'] != DONE:
            step['state'] = SKIPPED
    done = sum(1 for s in steps if s['state'] == DONE)
    return {
        'completed_at': profile.setup_completed_at,
        'term': todo_data['term'],
        'steps': steps,
        'done': done,
        'total': len(steps),
        'can_finish': all(s['state'] in (DONE, SKIPPED) for s in steps),
    }


class SetupView(APIView):
    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        return Response(build_setup())


class _SkipSerializer(serializers.Serializer):
    step = serializers.ChoiceField(choices=STEP_KEYS)
    skipped = serializers.BooleanField(default=True)

    def validate_step(self, value):
        if value not in SKIPPABLE:
            raise serializers.ValidationError('This step is needed to run the school, so it cannot be skipped.')
        return value


class SetupSkipView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request):
        data = _SkipSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            profile = SchoolProfile.objects.select_for_update().get(pk=SchoolProfile.load().pk)
            skipped = [k for k in (profile.setup_skipped or []) if k != data.validated_data['step']]
            if data.validated_data['skipped']:
                skipped.append(data.validated_data['step'])
            profile.setup_skipped = sorted(skipped, key=STEP_KEYS.index)
            profile.save(update_fields=['setup_skipped', 'updated_at'])
        return Response(build_setup())


class SetupFinishView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request):
        setup = build_setup()
        if not setup['can_finish']:
            left = [s['title'] for s in setup['steps'] if s['state'] not in (DONE, SKIPPED)]
            return Response(
                {'detail': f'Finish or skip these steps first: {", ".join(left)}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        profile = SchoolProfile.load()
        if profile.setup_completed_at is None:
            profile.setup_completed_at = timezone.now()
            profile.setup_completed_by = request.user
            profile.save(update_fields=['setup_completed_at', 'setup_completed_by', 'updated_at'])
        return Response(build_setup())


class SetupReopenView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request):
        profile = SchoolProfile.load()
        profile.setup_completed_at = None
        profile.setup_completed_by = None
        profile.save(update_fields=['setup_completed_at', 'setup_completed_by', 'updated_at'])
        return Response(build_setup())
