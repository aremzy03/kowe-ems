"""
Report card PDF generation via WeasyPrint.

Ranks / averages come from materialized ``TermResult`` / ``TermResultSummary``.
Callers must run ``POST /api/assessment/results/recompute/`` first — this
module does not recompute on the fly (same explicit-trigger strategy as
Phase 2 Prompt 4).

Attendance uses compute-on-read ``compute_term_attendance_summary``. Zero
daily marks → "Attendance data not available" rather than misleading zeros.
School days come from the school calendar (weekdays in the term minus
holidays and closures), or the admin's ``Term.total_school_days`` override.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from academics.models import Enrollment, Student, Term
from assessment.models import (
    AssessmentComponent,
    Score,
    TermResult,
    TermResultSummary,
)
from memberships.models import SchoolMembership
from memberships.permissions import resolve_request_membership


@dataclass(frozen=True)
class ReportCardAttendance:
    """Attendance block for the report-card PDF (compute-on-read)."""

    available: bool
    message: str
    days_present: int | None = None
    days_absent: int | None = None
    days_late: int | None = None
    days_excused: int | None = None
    days_marked: int | None = None
    days_attended: int | None = None
    total_school_days: int | None = None
    attendance_percentage: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            'available': self.available,
            'message': self.message,
            'days_present': self.days_present,
            'days_absent': self.days_absent,
            'days_late': self.days_late,
            'days_excused': self.days_excused,
            'days_marked': self.days_marked,
            'days_attended': self.days_attended,
            'total_school_days': self.total_school_days,
            'attendance_percentage': self.attendance_percentage,
        }


# Backward-compatible alias for any imports of the Phase 2/3 interim name.
AttendancePlaceholder = ReportCardAttendance

ATTENDANCE_NOT_AVAILABLE = ReportCardAttendance(
    available=False,
    message='Attendance data not available',
)


def get_attendance_summary_for_report(*, student, term) -> ReportCardAttendance:
    """
    Resolve attendance for the report card via compute-on-read summary.

    Never raises on missing attendance helpers. Zero DailyAttendance rows
    → available=False (no misleading all-absent zeros). Percentage is
    attended (present + late) over the days the register was taken.
    """
    try:
        from attendance.services import (  # noqa: WPS433
            compute_term_attendance_summary,
        )
    except ImportError:
        return ATTENDANCE_NOT_AVAILABLE

    try:
        summary = compute_term_attendance_summary(student=student, term=term)
    except Exception:
        # Unexpected failure must never 500 report-card generation.
        return ATTENDANCE_NOT_AVAILABLE

    if not summary.available:
        return ReportCardAttendance(
            available=False,
            message=summary.message or 'Attendance data not available',
            total_school_days=summary.total_school_days,
        )

    pct = summary.attendance_percentage
    return ReportCardAttendance(
        available=True,
        message='',
        days_present=summary.days_present,
        days_absent=summary.days_absent,
        days_late=summary.days_late,
        days_excused=summary.days_excused,
        days_marked=summary.days_marked,
        days_attended=summary.days_attended,
        total_school_days=summary.total_school_days,
        attendance_percentage=str(pct) if pct is not None else None,
    )


def _school_name() -> str:
    tenant = getattr(connection, 'tenant', None)
    if tenant is not None and getattr(tenant, 'school_name', None):
        return tenant.school_name
    # ``schema_context`` may set schema_name without attaching a Tenant instance.
    schema = getattr(connection, 'schema_name', None)
    if schema and schema != 'public':
        try:
            from platform_admin.models import Tenant

            name = (
                Tenant.objects.filter(schema_name=schema)
                .values_list('school_name', flat=True)
                .first()
            )
            if name:
                return name
        except Exception:
            pass
    return 'School'


def _ordinal(n: int | None) -> str:
    if n is None:
        return '—'
    # English ordinals for class position (1st, 2nd, 3rd, 4th…).
    if 10 <= (n % 100) <= 20:
        suffix = 'th'
    else:
        suffix = {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    return f'{n}{suffix}'


def _plain_number(value: Decimal | None) -> str:
    """Score for the printed card: 16.00 -> 16, 16.50 -> 16.5, None -> ''."""
    if value is None:
        return ''
    text = format(Decimal(value).normalize(), 'f')
    return text


def _column_order_key(name: str) -> tuple[int, str]:
    """Continuous assessments first, then the exam, as Nigerian cards print them."""
    return (1 if 'exam' in name.lower() else 0, name.lower())


def subject_class_stats(
    *, student_id, term, class_level_id, arm_id, subject_ids
) -> dict[Any, dict[str, Any]]:
    """
    Per-subject class figures for the report card: lowest, highest, class
    average, this student's position and how many were ranked.

    Read from the stored ``TermResult`` totals of students actively enrolled
    in the same class, arm and term, so they match the last recompute like
    the overall position does. Only assessed results count. Ties share a
    position (competition ranking, as for the overall class position).
    """
    from assessment.services import _competition_ranks

    if not subject_ids:
        return {}
    classmates = Enrollment.objects.filter(
        class_level_id=class_level_id,
        arm_id=arm_id,
        term=term,
        status=Enrollment.Status.ACTIVE,
    ).values_list('student_id', flat=True)
    scores_by_subject: dict[Any, list[tuple[Decimal, Any]]] = {}
    for subject_id, sid, score in TermResult.objects.filter(
        term=term,
        subject_id__in=subject_ids,
        student_id__in=classmates,
        is_assessed=True,
    ).values_list('subject_id', 'student_id', 'computed_score'):
        scores_by_subject.setdefault(subject_id, []).append((score, sid))

    stats: dict[Any, dict[str, Any]] = {}
    for subject_id, rows in scores_by_subject.items():
        rows.sort(key=lambda row: -row[0])
        ordered = [score for score, _ in rows]
        ranks = _competition_ranks(ordered)
        position = next(
            (rank for (_, sid), rank in zip(rows, ranks, strict=True) if sid == student_id),
            None,
        )
        average = (sum(ordered, Decimal('0')) / Decimal(len(ordered))).quantize(Decimal('0.01'))
        stats[subject_id] = {
            'lowest': _plain_number(ordered[-1]),
            'highest': _plain_number(ordered[0]),
            'class_average': f'{average}',
            'position': _ordinal(position) if position is not None else '',
            'out_of': len(ordered),
        }
    return stats


def build_report_card_context(*, student: Student, term: Term) -> dict[str, Any]:
    """
    Assemble template context from TermResult + TermResultSummary + Scores.

    Raises ``ValidationError`` when no summary exists — PDF ranks require an
    explicit class recompute first.

    This does not check ``is_published``. The parent API refuses the PDF
    until an admin publishes; admin, teacher, and management-command
    renders still include unpublished results.
    """
    summary = (
        TermResultSummary.objects.select_related('student', 'term', 'term__session')
        .filter(student=student, term=term)
        .first()
    )
    if summary is None:
        raise ValidationError(
            "Results for this class haven't been calculated yet. Click Recompute on the Broadsheet (teachers) or Results (admins) page first. The report card needs the average and class position."
        )

    enrollment = (
        Enrollment.objects.select_related('class_level', 'arm', 'session')
        .filter(
            student=student,
            term=term,
            status=Enrollment.Status.ACTIVE,
        )
        .first()
    )

    subject_results = list(
        TermResult.objects.select_related('subject')
        .filter(student=student, term=term)
        .order_by('subject__name')
    )

    class_level_id = enrollment.class_level_id if enrollment else None
    components_by_subject: dict[Any, list[AssessmentComponent]] = {}
    if class_level_id is not None and subject_results:
        subject_ids = [r.subject_id for r in subject_results]
        for comp in AssessmentComponent.objects.filter(
            term=term,
            class_level_id=class_level_id,
            subject_id__in=subject_ids,
        ).order_by('name'):
            components_by_subject.setdefault(comp.subject_id, []).append(comp)

    score_map: dict[Any, Decimal] = {}
    component_ids = [
        c.pk for comps in components_by_subject.values() for c in comps
    ]
    if component_ids:
        for sc in Score.objects.filter(
            student=student,
            assessment_component_id__in=component_ids,
        ):
            score_map[sc.assessment_component_id] = sc.score

    from assessment.grading import grade_for, grading_scale, scale_rows

    scale = grading_scale()

    # One shared set of score columns for the whole card (1st CA, 2nd CA,
    # Exam...). A header shows the max mark when every subject agrees on it.
    column_names: list[str] = []
    column_maxes: dict[str, set[Decimal]] = {}
    for comps in components_by_subject.values():
        for comp in comps:
            if comp.name not in column_maxes:
                column_names.append(comp.name)
                column_maxes[comp.name] = set()
            column_maxes[comp.name].add(comp.max_score)
    column_names.sort(key=_column_order_key)
    score_columns = [
        {
            'name': name,
            'max_display': (
                _plain_number(next(iter(column_maxes[name])))
                if len(column_maxes[name]) == 1
                else ''
            ),
        }
        for name in column_names
    ]

    stats_by_subject = (
        subject_class_stats(
            student_id=student.pk,
            term=term,
            class_level_id=enrollment.class_level_id,
            arm_id=enrollment.arm_id,
            subject_ids=[r.subject_id for r in subject_results],
        )
        if enrollment is not None
        else {}
    )

    subjects_payload = []
    for result in subject_results:
        grade, grade_remark = (
            grade_for(result.computed_score, scale) if result.is_assessed else (None, None)
        )
        comps = components_by_subject.get(result.subject_id, [])
        breakdown = []
        for comp in comps:
            raw = score_map.get(comp.pk)
            breakdown.append(
                {
                    'name': comp.name,
                    'weight_percentage': comp.weight_percentage,
                    'max_score': comp.max_score,
                    'score': raw,
                    'score_display': (
                        f'{raw}' if raw is not None else '—'
                    ),
                }
            )
        by_name = {c['name']: c for c in breakdown}
        cells = [
            _plain_number(by_name[name]['score']) if name in by_name else ''
            for name in column_names
        ]
        stats = stats_by_subject.get(result.subject_id, {}) if result.is_assessed else {}
        subjects_payload.append(
            {
                'subject_name': result.subject.name,
                'score_cells': cells,
                'total_display': _plain_number(result.computed_score) if result.is_assessed else '',
                'stats': stats,
                'subject_code': result.subject.code,
                'computed_score': result.computed_score,
                'is_assessed': result.is_assessed,
                'computed_at': result.computed_at,
                'components': breakdown,
                'grade': grade,
                'grade_remark': grade_remark,
            }
        )

    attendance = get_attendance_summary_for_report(student=student, term=term)
    class_size = (
        Enrollment.objects.filter(
            class_level_id=enrollment.class_level_id,
            arm_id=enrollment.arm_id,
            term=term,
            status=Enrollment.Status.ACTIVE,
        ).count()
        if enrollment is not None
        else None
    )

    from academics.models import ClassTeacherAssignment
    from academics.school_profile import branding_context

    form_teacher_name = ''
    if enrollment is not None:
        assignment = (
            ClassTeacherAssignment.objects.filter(
                class_level_id=enrollment.class_level_id,
                arm_id=enrollment.arm_id,
                term=term,
            )
            .select_related('teacher')
            .first()
        )
        if assignment is not None:
            teacher = assignment.teacher
            form_teacher_name = f'{teacher.first_name} {teacher.last_name}'.strip()

    return {
        **branding_context(),
        'form_teacher_name': form_teacher_name,
        # Published cards are stored records: stamp them with the release
        # time, not "now", so the same data always renders the same bytes
        # (lets storage skip identical regenerations). Previews show now.
        'generated_at': (
            summary.published_at if summary.is_published and summary.published_at else timezone.now()
        ),
        'student': student,
        'student_name': f'{student.last_name}, {student.first_name}',
        'admission_number': student.admission_number,
        'term': term,
        'term_name': term.name,
        'session_name': term.session.name if term.session_id else '',
        'class_label': (
            f'{enrollment.class_level.name} {enrollment.arm.name}'
            if enrollment is not None
            else '—'
        ),
        'summary': summary,
        'overall_average': summary.overall_average,
        'class_position': summary.class_position,
        'class_position_display': (
            f'{_ordinal(summary.class_position)} of {class_size}'
            if summary.class_position is not None and class_size
            else _ordinal(summary.class_position)
        ),
        'class_size': class_size,
        'grading_scale': scale_rows(scale),
        'teacher_remark': summary.teacher_remark or '',
        'admin_remark': summary.admin_remark or '',
        'subjects': subjects_payload,
        'score_columns': score_columns,
        'attendance': attendance.as_dict(),
        'recompute_note': (
            'Averages and class position reflect the last explicit recompute '
            f'(summary computed at {summary.computed_at:%Y-%m-%d %H:%M}). '
            'They are not recalculated when this PDF is generated.'
        ),
    }


# Bump when report_card.html or its context changes what a printed card
# shows. Stored cards made with an older version are treated as missing and
# re-rendered on next download (documents.services.current_document).
REPORT_CARD_TEMPLATE_VERSION = '2'


def report_card_filename(student: Student, term: Term) -> str:
    """Download filename. Header-safe: no quotes / separators from user data (L-9)."""
    return re.sub(
        r'[^A-Za-z0-9._-]',
        '',
        f'report-card-{student.admission_number}-'
        f'{term.session.name if term.session_id else ""}-{term.name}.pdf'.replace('/', '-'),
    ) or 'report-card.pdf'


def render_report_card_html(*, student: Student, term: Term) -> str:
    """Render the report-card HTML template (WeasyPrint input)."""
    context = build_report_card_context(student=student, term=term)
    return render_to_string('assessment/report_card.html', context)


def render_report_card_pdf(*, student: Student, term: Term) -> bytes:
    """
    Render HTML → PDF bytes via WeasyPrint.

    Requires system libraries (Pango, etc.). Import is local so the rest of
    the assessment app still loads if WeasyPrint is missing in a tool env.
    """
    from documents.pdf import render_pdf

    html = render_report_card_html(student=student, term=term)
    return render_pdf(html)


def assert_actor_may_edit_remarks(
    *,
    request,
    student: Student,
    term: Term,
    fields: set[str],
) -> SchoolMembership:
    """
    Teacher: ``teacher_remark`` only, and only as the form (class) teacher
    of the student's class/arm/term (``ClassTeacherAssignment``). It is the
    class teacher's comment on the report card, so a subject teacher who
    merely teaches the class cannot overwrite it.
    Admin: ``admin_remark`` and/or ``teacher_remark`` for any student.
    """
    membership = resolve_request_membership(request)
    if membership is None:
        raise ValidationError('Active membership at this school is required.')

    unknown = fields - {'teacher_remark', 'admin_remark'}
    if unknown:
        raise ValidationError(f'Unknown remark fields: {sorted(unknown)}')
    if not fields:
        raise ValidationError('Provide teacher_remark and/or admin_remark.')

    if membership.role == SchoolMembership.Role.ADMIN:
        return membership

    if membership.role == SchoolMembership.Role.TEACHER:
        if 'admin_remark' in fields:
            raise ValidationError(
                'Only school admins may set admin_remark.'
            )
        from assessment.services import (
            RESULTS_FROZEN_DETAIL,
            student_results_published,
        )

        if student_results_published(student_id=student.pk, term_id=term.pk):
            raise ValidationError(RESULTS_FROZEN_DETAIL)
        from academics.models import ClassTeacherAssignment

        enrollment = (
            Enrollment.objects.filter(
                student_id=student.pk,
                term_id=term.pk,
                status=Enrollment.Status.ACTIVE,
            )
            .select_related('class_level', 'arm')
            .first()
        )
        if enrollment is None:
            raise ValidationError('Student has no active enrollment for this term.')
        is_form_teacher = ClassTeacherAssignment.objects.filter(
            teacher_id=request.user.pk,
            class_level_id=enrollment.class_level_id,
            arm_id=enrollment.arm_id,
            term_id=term.pk,
        ).exists()
        if not is_form_teacher:
            raise PermissionDenied(
                'Only the form teacher of '
                f'{enrollment.class_level.name} {enrollment.arm.name} can write the '
                "class teacher's remark for this student."
            )
        return membership

    raise ValidationError('Only school admins or teachers may edit remarks.')


@transaction.atomic
def update_term_result_remarks(
    *,
    student: Student,
    term: Term,
    teacher_remark: str | None = None,
    admin_remark: str | None = None,
) -> TermResultSummary:
    """
    Patch remarks on an existing TermResultSummary.

    Summary must already exist (created by class recompute). Does not invent
    averages/ranks — remarks alone are not enough to mint a summary row.
    """
    summary = (
        TermResultSummary.objects.select_for_update()
        .filter(student=student, term=term)
        .first()
    )
    if summary is None:
        raise ValidationError(
            "Results for this class haven't been calculated yet. Click Recompute on the Broadsheet (teachers) or Results (admins) page first."
        )
    update_fields = []
    if teacher_remark is not None:
        summary.teacher_remark = teacher_remark
        update_fields.append('teacher_remark')
    if admin_remark is not None:
        summary.admin_remark = admin_remark
        update_fields.append('admin_remark')
    if update_fields:
        summary.save(update_fields=update_fields)
        if summary.is_published:
            # Remarks are printed on the card: rebuild the stored copy.
            from documents.services import queue_report_cards

            queue_report_cards([summary.pk])
    return summary


def remark_roster(*, request, term: Term) -> list[dict[str, Any]]:
    """
    Students whose class teacher's remark the caller may write this term,
    with the remark already saved (if any).

    Teacher: students in the classes they are form teacher of
    (``ClassTeacherAssignment``) for ``term``. Admin: every active
    enrollment in the term. ``can_edit`` is false when there is no result
    summary yet (recompute first) or, for teachers, when results are
    published.
    """
    from academics.models import ClassTeacherAssignment

    membership = resolve_request_membership(request)
    if membership is None:
        raise ValidationError('Active membership at this school is required.')

    enrollments = Enrollment.objects.filter(
        term_id=term.pk, status=Enrollment.Status.ACTIVE,
    ).select_related('student', 'class_level', 'arm')

    if membership.role == SchoolMembership.Role.TEACHER:
        form_classes = list(
            ClassTeacherAssignment.objects.filter(
                teacher_id=request.user.pk, term_id=term.pk,
            ).values_list('class_level_id', 'arm_id')
        )
        if not form_classes:
            return []
        from django.db.models import Q

        scope = Q()
        for class_level_id, arm_id in form_classes:
            scope |= Q(class_level_id=class_level_id, arm_id=arm_id)
        enrollments = enrollments.filter(scope)
    elif membership.role != SchoolMembership.Role.ADMIN:
        raise PermissionDenied('Only admins and form teachers write remarks.')

    enrollments = enrollments.order_by(
        'class_level__order', 'class_level__name', 'arm__name', 'student__last_name', 'student__first_name',
    )
    summaries = {
        s.student_id: s
        for s in TermResultSummary.objects.filter(
            term_id=term.pk,
            student_id__in=[e.student_id for e in enrollments],
        )
    }
    is_teacher = membership.role == SchoolMembership.Role.TEACHER
    rows = []
    for enrollment in enrollments:
        student = enrollment.student
        summary = summaries.get(student.pk)
        published = bool(summary and summary.is_published)
        rows.append({
            'student': str(student.pk),
            'student_name': f'{student.last_name} {student.first_name}'.strip(),
            'admission_number': student.admission_number,
            'class_level': str(enrollment.class_level_id),
            'arm': str(enrollment.arm_id),
            'class_name': f'{enrollment.class_level.name} {enrollment.arm.name}',
            'has_summary': summary is not None,
            'is_published': published,
            'teacher_remark': summary.teacher_remark if summary else '',
            'admin_remark': summary.admin_remark if summary else '',
            'can_edit': summary is not None and not (is_teacher and published),
        })
    return rows
