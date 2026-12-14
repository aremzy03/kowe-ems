"""
Scheme helpers for AssessmentComponent (set / clone) and Score upsert.

Schemes are keyed by (subject, class_level, term). Weights across the scheme
must always sum to exactly 100 after a successful write.

Score upsert is idempotent on (student, assessment_component): retries update
in place and never duplicate rows (Phase 2 Prompt 3 / Prompt 7 offline check).

Term averages and class ranks are materialized in TermResult / TermResultSummary
and recomputed only via explicit service calls (API recompute endpoint or
management command) — never on Score save — so ranks do not flicker mid-entry.

Broadsheet (Prompt 5) is a read-only grid: live weighted subject totals from
current Scores for table display; ranks still require explicit recompute.
"""

import logging
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from academics.models import Enrollment, Student
from config import analytics
from academics.teacher_assignments import assignments_for_teacher, teacher_has_assignment
from assessment.models import (
    WEIGHT_TOTAL_REQUIRED,
    AssessmentComponent,
    AuditLog,
    Score,
    TermResult,
    TermResultSummary,
    validate_scheme_weights_equal_100,
)
from documents.models import StoredDocument
from documents.services import discard_current, queue_report_cards
from memberships.models import SchoolMembership
from memberships.permissions import resolve_request_membership

logger = logging.getLogger(__name__)

STUDENT_NOT_FOUND = 'Student not found.'

TWOPLACES = Decimal('0.01')


def _quantize(value: Decimal) -> Decimal:
    return Decimal(value).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def _weights_sum(components):
    return sum((Decimal(str(c['weight_percentage'])) for c in components), Decimal('0'))


@transaction.atomic
def replace_scheme(*, subject, class_level, term, components):
    """
    Replace all components for subject+class_level+term with ``components``.

    ``components`` is a list of dicts with keys:
    name, weight_percentage, max_score.

    Raises ``django.core.exceptions.ValidationError`` if weights ≠ 100 or
    names collide within the payload.
    """
    if not components:
        AssessmentComponent.objects.filter(
            subject=subject,
            class_level=class_level,
            term=term,
        ).delete()
        return []

    total = _weights_sum(components)
    if total != WEIGHT_TOTAL_REQUIRED:
        from django.core.exceptions import ValidationError

        raise ValidationError(
            f'Assessment component weights for this subject, class level, and '
            f'term must sum to {WEIGHT_TOTAL_REQUIRED}%. '
            f'Current total would be {total}%.'
        )

    names = [c['name'].strip() for c in components]
    if len(names) != len(set(names)):
        from django.core.exceptions import ValidationError

        raise ValidationError(
            'Component names must be unique within a subject/class/term scheme.'
        )

    AssessmentComponent.objects.filter(
        subject=subject,
        class_level=class_level,
        term=term,
    ).delete()

    created = [
        AssessmentComponent.objects.create(
            subject=subject,
            class_level=class_level,
            term=term,
            name=item['name'].strip(),
            weight_percentage=item['weight_percentage'],
            max_score=item['max_score'],
        )
        for item in components
    ]
    # Defense in depth after write.
    validate_scheme_weights_equal_100(
        subject_id=subject.pk,
        class_level_id=class_level.pk,
        term_id=term.pk,
    )
    return created


@transaction.atomic
def clone_scheme(
    *,
    source_subject,
    source_class_level,
    source_term,
    target_subject,
    target_class_level,
    target_term,
    overwrite=False,
):
    """
    Copy components from a source scheme onto a target subject/class/term.

    If the target already has components and ``overwrite`` is False, raises
    ValidationError. When ``overwrite`` is True, target components are replaced.
    """
    from django.core.exceptions import ValidationError

    source_qs = AssessmentComponent.objects.filter(
        subject=source_subject,
        class_level=source_class_level,
        term=source_term,
    ).order_by('name')
    if not source_qs.exists():
        raise ValidationError(
            'Source scheme has no assessment components to clone.'
        )

    # Source must already be a valid 100% scheme.
    validate_scheme_weights_equal_100(
        subject_id=source_subject.pk,
        class_level_id=source_class_level.pk,
        term_id=source_term.pk,
    )

    target_exists = AssessmentComponent.objects.filter(
        subject=target_subject,
        class_level=target_class_level,
        term=target_term,
    ).exists()
    if target_exists and not overwrite:
        raise ValidationError(
            'Target scheme already has components. Pass overwrite=true to replace them.'
        )

    payload = [
        {
            'name': c.name,
            'weight_percentage': c.weight_percentage,
            'max_score': c.max_score,
        }
        for c in source_qs
    ]
    return replace_scheme(
        subject=target_subject,
        class_level=target_class_level,
        term=target_term,
        components=payload,
    )


def enrollment_for_score_scope(*, student, assessment_component):
    """
    Active enrollment placing ``student`` in the component's class_level+term.

    Arm comes from enrollment — required for ClassSubjectAssignment checks
    (components have no arm; teachers are assigned per arm).
    """
    return (
        Enrollment.objects.filter(
            student_id=student.pk if hasattr(student, 'pk') else student,
            class_level_id=assessment_component.class_level_id,
            term_id=assessment_component.term_id,
            status=Enrollment.Status.ACTIVE,
        )
        .select_related('arm', 'class_level', 'term')
        .first()
    )


def assignment_scope_for_score(*, student, assessment_component):
    """
    Return (subject_id, class_level_id, arm_id, term_id) for a score target.

    ``arm_id`` is None when the student has no matching active enrollment.
    """
    enrollment = enrollment_for_score_scope(
        student=student,
        assessment_component=assessment_component,
    )
    return (
        assessment_component.subject_id,
        assessment_component.class_level_id,
        enrollment.arm_id if enrollment is not None else None,
        assessment_component.term_id,
    )


def validate_score_value(*, score, assessment_component):
    """Reject scores outside [0, max_score] with a clear message (no clamping)."""
    score = Decimal(str(score))
    max_score = assessment_component.max_score
    if score < Decimal('0'):
        raise ValidationError({'score': 'Score cannot be negative.'})
    if score > max_score:
        raise ValidationError(
            {
                'score': (
                    f'Score {score} exceeds max score {max_score} for '
                    f'{assessment_component.name}.'
                )
            }
        )
    return score


RESULTS_FROZEN_DETAIL = (
    'Results for this term are published. A school admin must unpublish the '
    'class on the Results page before they can change.'
)


class MissingMarksError(ValidationError):
    """Publish refused: scores are missing. ``missing`` is the breakdown."""

    def __init__(self, missing):
        self.missing = missing
        super().__init__(
            f"Some marks are missing: {missing_marks_message(missing)} "
            'Unmarked subjects are left out of averages and show as '
            '"Not assessed" on report cards. Publish anyway, or ask the '
            'teachers to finish and recompute first.'
        )


def student_results_published(*, student_id, term_id):
    return TermResultSummary.objects.filter(
        student_id=student_id, term_id=term_id, is_published=True,
    ).exists()


def class_results_published(*, class_level_id, arm_id, term_id):
    student_ids = Enrollment.objects.filter(
        class_level_id=class_level_id,
        arm_id=arm_id,
        term_id=term_id,
        status=Enrollment.Status.ACTIVE,
    ).values('student_id')
    return TermResultSummary.objects.filter(
        student_id__in=student_ids, term_id=term_id, is_published=True,
    ).exists()


def _check_may_enter_score(*, membership, enrollment, frozen, assigned):
    """
    The score-entry rules, shared by single and bulk saves.

    ``frozen`` and ``assigned`` are callables, so a single save only runs
    the queries it needs.
    """
    if membership is None:
        raise ValidationError('Active membership at this school is required.')

    if enrollment is None:
        raise ValidationError(
            {
                'student_id': (
                    'Student has no active enrollment for this component\'s '
                    'class level and term.'
                )
            }
        )

    # Published results are frozen for everyone, admins included, so a
    # parent never sees numbers change silently (audit M-9).
    if frozen():
        raise ValidationError(RESULTS_FROZEN_DETAIL)

    if membership.role == SchoolMembership.Role.ADMIN:
        return

    if membership.role != SchoolMembership.Role.TEACHER:
        raise ValidationError(
            'Only school admins or assigned teachers may enter scores.'
        )

    if not assigned():
        raise ValidationError(
            'You are not assigned to teach this class/subject/term. '
            'Ask a school admin to create a ClassSubjectAssignment.'
        )


def assert_actor_may_enter_score(*, request, student, assessment_component):
    """
    Admin: any score in the tenant (student must still be enrolled).
    Teacher: must hold ClassSubjectAssignment for the student's arm +
    component subject/class/term.
    """
    enrollment = enrollment_for_score_scope(
        student=student,
        assessment_component=assessment_component,
    )
    _check_may_enter_score(
        membership=resolve_request_membership(request),
        enrollment=enrollment,
        frozen=lambda: student_results_published(
            student_id=student.pk, term_id=assessment_component.term_id,
        ),
        assigned=lambda: teacher_has_assignment(
            request.user,
            subject_id=assessment_component.subject_id,
            class_level_id=assessment_component.class_level_id,
            arm_id=enrollment.arm_id,
            term_id=assessment_component.term_id,
        ),
    )
    return enrollment


@transaction.atomic
def upsert_score(*, student, assessment_component, score, entered_by):
    """
    Create or update a Score for (student, assessment_component).

    Idempotent: submitting the same score again returns the existing row
    without rewriting (so AuditLog signals do not fire a no-op change).

    Returns ``(score_obj, created, changed)``.
    """
    score = validate_score_value(
        score=score,
        assessment_component=assessment_component,
    )

    existing = (
        Score.objects.select_for_update()
        .filter(
            student_id=student.pk,
            assessment_component_id=assessment_component.pk,
        )
        .first()
    )
    if existing is not None:
        if existing.score == score:
            return existing, False, False
        existing.score = score
        existing.entered_by = entered_by
        existing.full_clean()
        existing.save()
        return existing, False, True

    try:
        # Savepoint so a concurrent-create IntegrityError does not abort
        # the outer atomic block (PostgreSQL).
        with transaction.atomic():
            obj = Score(
                student=student,
                assessment_component=assessment_component,
                score=score,
                entered_by=entered_by,
            )
            obj.full_clean()
            obj.save()
            return obj, True, True
    except IntegrityError:
        existing = Score.objects.select_for_update().get(
            student_id=student.pk,
            assessment_component_id=assessment_component.pk,
        )
        if existing.score == score:
            return existing, False, False
        existing.score = score
        existing.entered_by = entered_by
        existing.full_clean()
        existing.save()
        return existing, False, True


BULK_SAVE_ATTEMPTS = 3


def bulk_upsert_scores(*, request, entries):
    """
    Save many marks with a fixed number of queries, whatever the class size.

    ``entries`` is a list of ``{student_id, assessment_component_id, score}``.
    Same rules and audit rows as ``assert_actor_may_enter_score`` followed by
    ``upsert_score`` per entry: a bad entry fails alone, an unchanged mark is
    not rewritten, and the same cell twice keeps the last value. The good
    entries are saved together, in one transaction.

    Returns one item per entry, in order: ``(score, created, changed)``, or
    that entry's errors: a ``ValidationError``, or a dict for an unknown id.
    """
    for attempt in range(1, BULK_SAVE_ATTEMPTS + 1):
        try:
            with transaction.atomic():
                return _bulk_upsert_scores(request=request, entries=entries)
        except IntegrityError:
            # Someone else added one of these marks after we looked. Nothing
            # of ours was saved; run again and update their row instead.
            if attempt == BULK_SAVE_ATTEMPTS:
                raise


def _bulk_upsert_scores(*, request, entries):
    user = request.user
    membership = resolve_request_membership(request)
    student_ids = {entry['student_id'] for entry in entries}
    component_ids = {entry['assessment_component_id'] for entry in entries}
    students = set(Student.objects.filter(pk__in=student_ids).values_list('pk', flat=True))
    components = AssessmentComponent.objects.in_bulk(component_ids)
    term_ids = {component.term_id for component in components.values()}
    enrollments = {
        (row.student_id, row.class_level_id, row.term_id): row
        for row in Enrollment.objects.filter(
            student_id__in=students, term_id__in=term_ids, status=Enrollment.Status.ACTIVE,
        )
    }
    frozen = set(
        TermResultSummary.objects.filter(
            student_id__in=students, term_id__in=term_ids, is_published=True,
        ).values_list('student_id', 'term_id')
    )
    assigned = set(
        assignments_for_teacher(user)
        .filter(term_id__in=term_ids)
        .values_list('subject_id', 'class_level_id', 'arm_id', 'term_id')
    )
    # Locked in a fixed order, so two saves of the same class can't deadlock.
    current = {
        (row.student_id, row.assessment_component_id): row
        for row in Score.objects.select_for_update()
        .filter(student_id__in=students, assessment_component_id__in=components)
        .order_by('student_id', 'assessment_component_id')
    }

    now = timezone.now()
    results, new, updated, audit = [], {}, {}, []
    for entry in entries:
        key = (entry['student_id'], entry['assessment_component_id'])
        student_id, component_id = key
        if student_id not in students:
            results.append({'student_id': STUDENT_NOT_FOUND})
            continue
        component = components.get(component_id)
        if component is None:
            results.append({'assessment_component_id': 'Assessment component not found.'})
            continue
        try:
            enrollment = enrollments.get((student_id, component.class_level_id, component.term_id))
            _check_may_enter_score(
                membership=membership,
                enrollment=enrollment,
                frozen=lambda: (student_id, component.term_id) in frozen,
                assigned=lambda: (
                    component.subject_id, component.class_level_id, enrollment.arm_id, component.term_id,
                ) in assigned,
            )
            value = validate_score_value(score=entry['score'], assessment_component=component)
        except ValidationError as exc:
            results.append(exc)
            continue

        row = current.get(key)
        if row is not None and row.score == value:
            results.append((row, False, False))
            continue
        old_value = row.score if row is not None else None
        created = row is None
        if created:
            row = Score(student_id=student_id, assessment_component_id=component_id)
            current[key] = new[key] = row
        elif key not in new:
            updated[key] = row
        row.score, row.entered_by, row.updated_at = value, user, now
        audit.append(
            AuditLog(
                student_id=student_id, assessment_component_id=component_id,
                old_value=old_value, new_value=value, changed_by=user,
            )
        )
        results.append((row, created, True))

    if new:
        Score.objects.bulk_create([new[key] for key in sorted(new)])
    if updated:
        Score.objects.bulk_update(updated.values(), ['score', 'entered_by', 'updated_at'])
    # Bulk writes send no signals, so the audit rows signals.py would add
    # are written here.
    AuditLog.objects.bulk_create(audit)
    return results


def weighted_subject_total(components, raw_scores):
    """
    Weighted subject total: the sum of (raw / max_score) × weight_percentage.

    ``raw_scores`` maps component id → raw mark. A missing mark adds 0, so
    partial entry still gives a total. Quantized to 2 places.
    """
    total = Decimal('0')
    for component in components:
        raw = raw_scores.get(component.pk)
        if raw is None or component.max_score <= 0:
            continue
        total += (
            Decimal(str(raw)) / Decimal(str(component.max_score))
        ) * Decimal(str(component.weight_percentage))
    return _quantize(total)


def class_missing_marks(*, class_level, arm, term):
    """
    Scores not yet entered for one class arm and term, from the live scheme.

    Returns ``{'missing_scores', 'students_affected', 'subjects': [...],
    'by_student': {student_id: count}}``. Each subject entry has
    ``subject``, ``subject_name``, ``missing_scores``, ``students_missing``
    and ``unmarked`` (no student has any score in it). Used by the admin
    Results page and as the publish gate.
    """
    class_level_id = _ids(class_level)
    arm_id = _ids(arm)
    term_id = _ids(term)
    student_ids = list(
        Enrollment.objects.filter(
            class_level_id=class_level_id,
            arm_id=arm_id,
            term_id=term_id,
            status=Enrollment.Status.ACTIVE,
        ).values_list('student_id', flat=True)
    )
    components = list(
        AssessmentComponent.objects.filter(
            class_level_id=class_level_id, term_id=term_id,
        ).select_related('subject')
    )
    scored = set(
        Score.objects.filter(
            student_id__in=student_ids,
            assessment_component_id__in=[c.pk for c in components],
        ).values_list('student_id', 'assessment_component_id')
    )
    by_subject = {}
    by_student = {}
    for component in components:
        entry = by_subject.setdefault(
            component.subject_id,
            {
                'subject': str(component.subject_id),
                'subject_name': component.subject.name,
                'missing_scores': 0,
                '_students': set(),
                '_scored': 0,
            },
        )
        for student_id in student_ids:
            if (student_id, component.pk) in scored:
                entry['_scored'] += 1
                continue
            entry['missing_scores'] += 1
            entry['_students'].add(student_id)
            by_student[str(student_id)] = by_student.get(str(student_id), 0) + 1

    subjects = []
    for entry in sorted(by_subject.values(), key=lambda e: e['subject_name']):
        if not entry['missing_scores']:
            continue
        subjects.append(
            {
                'subject': entry['subject'],
                'subject_name': entry['subject_name'],
                'missing_scores': entry['missing_scores'],
                'students_missing': len(entry['_students']),
                'unmarked': entry['_scored'] == 0,
            }
        )
    return {
        'missing_scores': sum(s['missing_scores'] for s in subjects),
        'students_affected': len(by_student),
        'subjects': subjects,
        'by_student': by_student,
    }


def missing_marks_message(missing):
    """One sentence for the admin, e.g. 'English has no marks; Maths is missing 3 scores.'"""
    parts = []
    for subject in missing['subjects']:
        if subject['unmarked']:
            parts.append(f"{subject['subject_name']} has no marks yet")
        else:
            n = subject['missing_scores']
            parts.append(
                f"{subject['subject_name']} is missing {n} score{'s' if n != 1 else ''} "
                f"({subject['students_missing']} student{'s' if subject['students_missing'] != 1 else ''})"
            )
    return '; '.join(parts) + '.' if parts else ''



def _competition_ranks(ordered_averages):
    """
    Competition ranking (1, 2, 2, 4) over a sequence of Decimal averages
    already sorted descending. Equal averages share the same position;
    the next distinct average skips ahead.
    """
    ranks = []
    position = 1
    for index, average in enumerate(ordered_averages):
        if index > 0 and average < ordered_averages[index - 1]:
            position = index + 1
        ranks.append(position)
    return ranks


@transaction.atomic
def recompute_class_term_summaries(*, class_level, arm, term):
    """
    Recompute TermResult for every enrolled student × scheme subject, then
    TermResultSummary overall_average + class_position for the whole class.

    Ranking is competition-style within this class_level + arm + term.
    Remarks on existing TermResultSummary rows are preserved.

    ``is_published`` and ``published_at`` are preserved. Recompute does
    not release results and does not queue parent notifications. New
    summary rows stay unpublished (model default).
    """
    class_level_id = class_level.pk if hasattr(class_level, 'pk') else class_level
    arm_id = arm.pk if hasattr(arm, 'pk') else arm
    term_id = term.pk if hasattr(term, 'pk') else term

    enrollments = list(
        Enrollment.objects.filter(
            class_level_id=class_level_id,
            arm_id=arm_id,
            term_id=term_id,
            status=Enrollment.Status.ACTIVE,
        )
        .select_related('student')
        .order_by('student__last_name', 'student__first_name', 'student_id')
    )

    components_by_subject = {}
    for component in AssessmentComponent.objects.filter(class_level_id=class_level_id, term_id=term_id):
        components_by_subject.setdefault(component.subject_id, []).append(component)

    raw_scores = {}  # student id → {component id: raw mark}
    for student_id, component_id, raw in Score.objects.filter(
        student_id__in=[e.student_id for e in enrollments],
        assessment_component__class_level_id=class_level_id,
        assessment_component__term_id=term_id,
    ).values_list('student_id', 'assessment_component_id', 'score'):
        raw_scores.setdefault(student_id, {})[component_id] = raw

    now = timezone.now()

    # A subject with no marks at all is left out of the average: counting it
    # as 0 reported an unmarked subject as a failed one.
    term_results = []
    averages = []
    for enrollment in enrollments:
        marks = raw_scores.get(enrollment.student_id, {})
        assessed = []
        for subject_id, components in components_by_subject.items():
            result = TermResult(
                student_id=enrollment.student_id,
                subject_id=subject_id,
                term_id=term_id,
                computed_score=weighted_subject_total(components, marks),
                computed_at=now,
                is_assessed=any(component.pk in marks for component in components),
            )
            term_results.append(result)
            if result.is_assessed:
                assessed.append(result.computed_score)
        averages.append(
            {
                'student_id': enrollment.student_id,
                'overall_average': (
                    _quantize(sum(assessed, Decimal('0')) / Decimal(len(assessed))) if assessed else Decimal('0.00')
                ),
                'last_name': enrollment.student.last_name,
                'first_name': enrollment.student.first_name,
            }
        )

    # Written in a fixed order, so two recomputes of a class can't deadlock.
    TermResult.objects.bulk_create(
        sorted(term_results, key=lambda r: (r.student_id, r.subject_id)),
        update_conflicts=True,
        unique_fields=['student', 'subject', 'term'],
        update_fields=['computed_score', 'computed_at', 'is_assessed'],
    )

    # Sort: higher average first; tie-break name for stable ordering of equals.
    averages.sort(
        key=lambda row: (
            -row['overall_average'],
            row['last_name'].lower(),
            row['first_name'].lower(),
            str(row['student_id']),
        )
    )
    ranks = _competition_ranks([row['overall_average'] for row in averages])

    positions = {
        row['student_id']: (row['overall_average'], position)
        for row, position in zip(averages, ranks, strict=True)
    }
    # Publication is an admin action and remarks belong to people: neither is
    # in update_fields, so a recompute cannot release, retract or wipe them.
    TermResultSummary.objects.bulk_create(
        [
            TermResultSummary(
                student_id=student_id, term_id=term_id, overall_average=average,
                class_position=position, computed_at=now,
            )
            for student_id, (average, position) in sorted(positions.items())
        ],
        update_conflicts=True,
        unique_fields=['student', 'term'],
        update_fields=['overall_average', 'class_position', 'computed_at'],
    )
    # Read back: an updated row keeps its own id, remarks and publication.
    saved = {
        summary.student_id: summary
        for summary in TermResultSummary.objects.filter(
            student_id__in=positions, term_id=term_id,
        ).select_related('student', 'term')
    }
    summaries = [saved[student_id] for student_id in positions]

    return {
        'class_level_id': class_level_id,
        'arm_id': arm_id,
        'term_id': term_id,
        'students': len(enrollments),
        'subjects': len(components_by_subject),
        'term_results_upserted': len(term_results),
        'summaries': summaries,
        'computed_at': now,
    }


def assert_actor_may_recompute_class(*, request, class_level, arm, term):
    """
    Admin: any class. Teacher: must hold at least one ClassSubjectAssignment
    for this class_level + arm + term (any subject).
    """
    membership = resolve_request_membership(request)
    if membership is None:
        raise ValidationError('Active membership at this school is required.')

    if class_results_published(
        class_level_id=_ids(class_level), arm_id=_ids(arm), term_id=_ids(term),
    ):
        raise ValidationError(RESULTS_FROZEN_DETAIL)

    if membership.role == SchoolMembership.Role.ADMIN:
        return

    if membership.role != SchoolMembership.Role.TEACHER:
        raise ValidationError(
            'Only school admins or assigned teachers may recompute results.'
        )

    from academics.models import ClassSubjectAssignment, ClassTeacherAssignment

    scope = {
        'teacher_id': request.user.pk,
        'class_level_id': _ids(class_level),
        'arm_id': _ids(arm),
        'term_id': _ids(term),
    }
    # Subject teachers of the class, and its form teacher (who needs results
    # calculated before writing remarks).
    if not (
        ClassSubjectAssignment.objects.filter(**scope).exists()
        or ClassTeacherAssignment.objects.filter(**scope).exists()
    ):
        raise ValidationError(
            "You don't teach this class this term. Ask a school admin to assign you."
        )


def assert_actor_may_view_broadsheet(
    *,
    request,
    class_level,
    arm,
    term,
    subject=None,
):
    """
    Admin: any class broadsheet (optional subject filter).
    Teacher: only class_level+arm+term they are assigned to; subjects limited
    to their ClassSubjectAssignment rows (optional subject must be one of them).

    Returns ``(membership, allowed_subject_ids)`` where ``allowed_subject_ids``
    is ``None`` for admin (all subjects) or a list of UUIDs for teachers.
    """
    from academics.models import ClassSubjectAssignment

    membership = resolve_request_membership(request)
    if membership is None:
        raise ValidationError('Active membership at this school is required.')

    class_level_id = class_level.pk if hasattr(class_level, 'pk') else class_level
    arm_id = arm.pk if hasattr(arm, 'pk') else arm
    term_id = term.pk if hasattr(term, 'pk') else term
    subject_id = (
        None
        if subject is None
        else (subject.pk if hasattr(subject, 'pk') else subject)
    )

    if membership.role == SchoolMembership.Role.ADMIN:
        return membership, None

    if membership.role != SchoolMembership.Role.TEACHER:
        raise ValidationError(
            'Only school admins or assigned teachers may view the broadsheet.'
        )

    assigned_subject_ids = list(
        ClassSubjectAssignment.objects.filter(
            teacher_id=request.user.pk,
            class_level_id=class_level_id,
            arm_id=arm_id,
            term_id=term_id,
        )
        .values_list('subject_id', flat=True)
        .distinct()
    )
    from academics.models import ClassTeacherAssignment

    # The form teacher sees the whole class's broadsheet (read-only), so
    # they can check every subject before writing remarks (item 11b).
    if ClassTeacherAssignment.objects.filter(
        teacher_id=request.user.pk,
        class_level_id=class_level_id,
        arm_id=arm_id,
        term_id=term_id,
    ).exists():
        return membership, None

    if not assigned_subject_ids:
        raise ValidationError(
            "You don't teach any subject in this class this term. "
            'Ask a school admin to assign you.'
        )

    if subject_id is not None and subject_id not in assigned_subject_ids:
        raise ValidationError(
            "You don't teach this subject in this class this term."
        )

    return membership, assigned_subject_ids


def build_broadsheet(*, class_level, arm, term, subject_ids=None, subject=None):
    """
    Build a table-ready broadsheet payload for one class_level + arm + term.

    ``subject_ids``: when set (teacher scope), only those subjects appear.
    ``subject``: optional further narrow to one subject (admin or teacher).

    Subject totals are **live** weighted sums from current Scores (same formula
    as TermResult recompute) so the grid stays useful during mark entry
    without requiring an explicit recompute. Rankings / TermResultSummary are
    unchanged until ``recompute_class_term_summaries``.

    Returns a dict shaped for a frontend table:
    - ``columns``: component columns + one ``subject_total`` column per subject
    - ``rows``: one per enrolled student; ``cells[column.key]`` holds the value
    """
    class_level_id = class_level.pk if hasattr(class_level, 'pk') else class_level
    arm_id = arm.pk if hasattr(arm, 'pk') else arm
    term_id = term.pk if hasattr(term, 'pk') else term
    subject_filter_id = (
        None
        if subject is None
        else (subject.pk if hasattr(subject, 'pk') else subject)
    )

    components_qs = (
        AssessmentComponent.objects.filter(
            class_level_id=class_level_id,
            term_id=term_id,
        )
        .select_related('subject')
        .order_by('subject__name', 'name')
    )
    if subject_ids is not None:
        components_qs = components_qs.filter(subject_id__in=subject_ids)
    if subject_filter_id is not None:
        components_qs = components_qs.filter(subject_id=subject_filter_id)

    components = list(components_qs)
    # Preserve subject order as first-seen in the ordered component list.
    subjects_ordered = []
    seen_subjects = set()
    components_by_subject = {}
    for component in components:
        sid = component.subject_id
        if sid not in seen_subjects:
            seen_subjects.add(sid)
            subjects_ordered.append(component.subject)
            components_by_subject[sid] = []
        components_by_subject[sid].append(component)

    columns = []
    for subj in subjects_ordered:
        for component in components_by_subject[subj.pk]:
            columns.append(
                {
                    'key': f'comp_{component.pk}',
                    'kind': 'component',
                    'label': component.name,
                    'subject': str(subj.pk),
                    'subject_name': subj.name,
                    'subject_code': subj.code,
                    'assessment_component_id': str(component.pk),
                    'weight_percentage': str(component.weight_percentage),
                    'max_score': str(component.max_score),
                }
            )
        columns.append(
            {
                'key': f'total_{subj.pk}',
                'kind': 'subject_total',
                'label': f'{subj.name} Total',
                'subject': str(subj.pk),
                'subject_name': subj.name,
                'subject_code': subj.code,
                'assessment_component_id': None,
                'weight_percentage': None,
                'max_score': None,
            }
        )

    enrollments = list(
        Enrollment.objects.filter(
            class_level_id=class_level_id,
            arm_id=arm_id,
            term_id=term_id,
            status=Enrollment.Status.ACTIVE,
        )
        .select_related('student')
        .order_by('student__last_name', 'student__first_name', 'student_id')
    )

    component_ids = [c.pk for c in components]
    student_ids = [e.student_id for e in enrollments]
    scores = Score.objects.filter(
        student_id__in=student_ids,
        assessment_component_id__in=component_ids,
    ).only('student_id', 'assessment_component_id', 'score')
    marks_by_student = {}
    for row in scores:
        marks_by_student.setdefault(row.student_id, {})[row.assessment_component_id] = row.score

    # Average and position come from the last Recompute, not live scores.
    summaries = {
        summary.student_id: summary
        for summary in TermResultSummary.objects.filter(
            student_id__in=student_ids, term_id=term_id,
        ).only('student_id', 'overall_average', 'class_position', 'computed_at')
    }
    computed_at = max(
        (summary.computed_at for summary in summaries.values()), default=None,
    )

    rows = []
    for enrollment in enrollments:
        student = enrollment.student
        summary = summaries.get(student.pk)
        marks = marks_by_student.get(student.pk, {})
        cells = {}
        for component in components:
            key = f'comp_{component.pk}'
            raw = marks.get(component.pk)
            cells[key] = str(raw) if raw is not None else None
        for subj in subjects_ordered:
            cells[f'total_{subj.pk}'] = str(
                weighted_subject_total(components_by_subject.get(subj.pk, []), marks)
            )
        rows.append(
            {
                'student': str(student.pk),
                'student_name': f'{student.last_name}, {student.first_name}',
                'admission_number': student.admission_number,
                'cells': cells,
                'overall_average': (
                    str(summary.overall_average) if summary is not None else None
                ),
                'class_position': (
                    summary.class_position if summary is not None else None
                ),
            }
        )

    return {
        'class_level': str(class_level_id),
        'class_level_name': class_level.name,
        'arm': str(arm_id),
        'arm_name': arm.name,
        'term': str(term_id),
        'term_name': term.name,
        'subjects': [
            {
                'subject': str(s.pk),
                'subject_name': s.name,
                'subject_code': s.code,
                'component_count': len(components_by_subject[s.pk]),
            }
            for s in subjects_ordered
        ],
        'columns': columns,
        'rows': rows,
        'student_count': len(rows),
        'computed_at': computed_at.isoformat() if computed_at else None,
        # Published results lock scores (item 11c): the grid shows read-only.
        'is_published': class_results_published(
            class_level_id=class_level_id, arm_id=arm_id, term_id=term_id,
        ),
        'stale_hint': (
            'Subject totals update as marks are entered. Class positions and '
            'averages only change when someone clicks Recompute.'
        ),
    }


def assert_actor_may_view_student_term_results(*, request, student, term):
    """
    Admin: any student. Teacher: assigned to the student's enrollment class
    for this term (any subject). Parent: linked via StudentGuardianLink.
    """
    from academics.parent_access import parent_has_link_to_student

    membership = resolve_request_membership(request)
    if membership is None:
        raise ValidationError('Active membership at this school is required.')

    if membership.role == SchoolMembership.Role.ADMIN:
        return

    if membership.role == SchoolMembership.Role.PARENT:
        if not parent_has_link_to_student(request.user, student.pk):
            # Same answer as a student that does not exist, so a parent
            # cannot probe which student IDs are real (audit L-8).
            raise ValidationError({'student': STUDENT_NOT_FOUND})
        return

    if membership.role != SchoolMembership.Role.TEACHER:
        raise ValidationError('You do not have permission to view these results.')

    enrollment = (
        Enrollment.objects.filter(
            student_id=student.pk,
            term_id=term.pk if hasattr(term, 'pk') else term,
            status=Enrollment.Status.ACTIVE,
        )
        .only('class_level_id', 'arm_id', 'term_id')
        .first()
    )
    if enrollment is None:
        raise ValidationError(
            'Student has no active enrollment for this term.'
        )

    from academics.models import ClassSubjectAssignment

    has_any = ClassSubjectAssignment.objects.filter(
        teacher_id=request.user.pk,
        class_level_id=enrollment.class_level_id,
        arm_id=enrollment.arm_id,
        term_id=enrollment.term_id,
    ).exists()
    if not has_any:
        raise ValidationError(
            'You are not assigned to teach this student\'s class/arm/term.'
        )


def _ids(value):
    return value.pk if hasattr(value, 'pk') else value


def _parent_users_for_student(student_id):
    """Users linked to this student through Guardian. Skips unclaimed profiles."""
    from academics.models import StudentGuardianLink

    links = (
        StudentGuardianLink.objects.filter(
            student_id=student_id,
            guardian__user__isnull=False,
        )
        .select_related('guardian__user')
        .order_by('guardian_id')
    )
    users = []
    seen = set()
    for link in links:
        user = link.guardian.user
        if user is None or user.pk in seen:
            continue
        seen.add(user.pk)
        users.append(user)
    return users


def _queue_result_published_notifications(summary_ids):
    """
    Queue email and WhatsApp for each linked parent of these summaries.

    Called from ``transaction.on_commit`` after the publish write commits,
    so ``send_*`` inserts its NotificationLog outside that transaction and
    the worker cannot start before the log row commits. One recipient
    failure is logged and skipped; it does not roll back publication and
    does not stop the other parents.
    """
    from communications.email_service import EmailNotificationService
    from communications.whatsapp_service import WhatsAppNotificationService

    email = EmailNotificationService()
    whatsapp = WhatsAppNotificationService()
    summaries = (
        TermResultSummary.objects.select_related('student', 'term')
        .filter(pk__in=summary_ids, is_published=True)
        .order_by('pk')
    )
    for summary in summaries:
        for parent in _parent_users_for_student(summary.student_id):
            for send in (
                email.send_result_published,
                whatsapp.send_result_published,
            ):
                try:
                    send(summary, parent)
                except Exception:
                    logger.exception(
                        'Could not queue result_published notification '
                        'for summary %s recipient %s',
                        summary.pk,
                        parent.pk,
                    )


def _capture_results_published(*, actor, class_level_id, term_id, count):
    if not analytics.is_enabled():
        return
    from academics.models import ClassLevel

    name = ClassLevel.objects.filter(pk=class_level_id).values_list('name', flat=True).first()
    analytics.capture_actor_on_commit(
        'results_published',
        actor=actor,
        properties={
            'class_level': name,
            'term_id': str(term_id),
            'newly_published_count': count,
        },
    )


def publish_class_term_results(
    *, class_level, arm, term, allow_missing_marks=False, actor=None,
):
    """
    Publish every TermResultSummary for the active class arm in this term.

    Sets ``is_published`` and ``published_at`` on each existing summary.
    Parents of a summary that was not already published are notified once,
    on commit, via email and WhatsApp. Publishing again refreshes
    ``published_at`` and does not queue another notification.

    Students with no summary yet are counted and left alone — recompute
    first. An empty class, or a class with no summaries at all, is an error.

    Scores still missing from the scheme block publishing unless
    ``allow_missing_marks`` (the admin confirmed). The error carries the
    breakdown under ``missing_marks``.
    """
    class_level_id = _ids(class_level)
    arm_id = _ids(arm)
    term_id = _ids(term)

    student_ids = list(
        Enrollment.objects.filter(
            class_level_id=class_level_id,
            arm_id=arm_id,
            term_id=term_id,
            status=Enrollment.Status.ACTIVE,
        ).values_list('student_id', flat=True)
    )
    if not student_ids:
        raise ValidationError(
            'No active enrollments for this class, arm, and term.'
        )

    missing = class_missing_marks(class_level=class_level_id, arm=arm_id, term=term_id)
    if missing['missing_scores'] and not allow_missing_marks:
        raise MissingMarksError(missing)

    now = timezone.now()
    with transaction.atomic():
        summaries = list(
            TermResultSummary.objects.select_for_update()
            .filter(student_id__in=student_ids, term_id=term_id)
            .order_by('pk')
        )
        if not summaries:
            raise ValidationError(
                "Results for this class haven't been calculated yet. Click Recompute on the Broadsheet (teachers) or Results (admins) page first."
            )
        notify_ids = [row.pk for row in summaries if not row.is_published]
        for row in summaries:
            row.is_published = True
            row.published_at = now
        TermResultSummary.objects.bulk_update(
            summaries,
            ['is_published', 'published_at'],
        )
        if notify_ids:
            # Report cards first: on_commit callbacks run in registration
            # order, so the PDF tasks are enqueued before the notifications
            # and most cards exist by the time parents click.
            queue_report_cards(notify_ids)
            # robust=True: a broker error must not turn a committed publish
            # into an HTTP 500. Per-recipient errors are logged inside.
            transaction.on_commit(
                lambda ids=tuple(notify_ids): _queue_result_published_notifications(ids),
                robust=True,
            )
            _capture_results_published(
                actor=actor,
                class_level_id=class_level_id,
                term_id=term_id,
                count=len(notify_ids),
            )
        published_ids = [row.pk for row in summaries]
        summarized_student_ids = {row.student_id for row in summaries}

    fresh = list(
        TermResultSummary.objects.select_related('student', 'term')
        .filter(pk__in=published_ids)
        .order_by('class_position', 'student__last_name', 'student_id')
    )
    return {
        'class_level_id': class_level_id,
        'arm_id': arm_id,
        'term_id': term_id,
        'published_count': len(fresh),
        'newly_published_count': len(notify_ids),
        'students_without_summary': len(set(student_ids) - summarized_student_ids),
        'published_at': now,
        'summaries': fresh,
    }


def regenerate_class_report_cards(*, class_level, arm, term):
    """
    Queue a rebuild of the stored report cards of a published class.

    For changes that don't regenerate cards by themselves, mainly
    attendance corrections after publishing. Parents keep the current copy
    until the new one is stored; identical cards are not stored again.
    Raises ``ValidationError`` if nothing in the class is published.
    """
    class_level_id = _ids(class_level)
    arm_id = _ids(arm)
    term_id = _ids(term)
    student_ids = Enrollment.objects.filter(
        class_level_id=class_level_id,
        arm_id=arm_id,
        term_id=term_id,
        status=Enrollment.Status.ACTIVE,
    ).values('student_id')
    summary_ids = list(
        TermResultSummary.objects.filter(
            student_id__in=student_ids, term_id=term_id, is_published=True,
        ).values_list('pk', flat=True)
    )
    if not summary_ids:
        raise ValidationError(
            "This class's results aren't published, so there are no report cards to regenerate."
        )
    with transaction.atomic():
        queued = queue_report_cards(summary_ids)
    return {
        'class_level_id': class_level_id,
        'arm_id': arm_id,
        'term_id': term_id,
        'queued': queued,
    }


def unpublish_class_term_results(*, class_level, arm, term):
    """
    Admin reopens a published class so scores can be corrected (audit M-9).

    Parents stop seeing the results until the class is published again.
    Publishing again notifies parents again, since the summaries are new
    releases.
    """
    class_level_id = _ids(class_level)
    arm_id = _ids(arm)
    term_id = _ids(term)
    student_ids = Enrollment.objects.filter(
        class_level_id=class_level_id,
        arm_id=arm_id,
        term_id=term_id,
        status=Enrollment.Status.ACTIVE,
    ).values('student_id')
    with transaction.atomic():
        published = TermResultSummary.objects.filter(
            student_id__in=student_ids, term_id=term_id, is_published=True,
        )
        summary_ids = list(published.select_for_update().values_list('pk', flat=True))
        count = TermResultSummary.objects.filter(pk__in=summary_ids).update(
            is_published=False, published_at=None,
        )
        # Stored cards are the published record; reopening discards them
        # (files deleted after commit) and the next publish regenerates.
        discard_current(StoredDocument.Kind.REPORT_CARD, summary_ids)
    logger.info(
        'Unpublished %s summaries for class_level=%s arm=%s term=%s',
        count, class_level_id, arm_id, term_id,
    )
    return {
        'class_level_id': class_level_id,
        'arm_id': arm_id,
        'term_id': term_id,
        'unpublished_count': count,
    }
