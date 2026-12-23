"""
One class on one page: its arms, form teachers, subjects, attendance and results.

- GET /api/academics/class-levels/overview/?term=            every class, one row each
- GET /api/academics/class-levels/{id}/overview/?term=&arm=  one class
- GET /api/academics/class-levels/{id}/students/?term=&arm=&search=&page=

Read-only. Figures follow the screens they summarise:

- Averages come from the stored results (the last recompute), like the report
  card. A student with no marks at all has no average, rather than a 0 that
  drags the class down.
- Attendance is present + late over days marked, and marks on days the
  calendar says were closed don't count (``compute_term_attendance_summary``).
- Withdrawn students are left out. Graduated ones stay, so a leavers' class
  still reads correctly after rollover.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, Max, Q

from academics.models import (
    Arm,
    ClassLevel,
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Enrollment,
    Subject,
)

ATTENDED = ('present', 'late')


def _person(user):
    return {'id': str(user.pk), 'name': user.get_full_name() or user.email}


def _ratio(top, bottom, scale=1):
    """``top × scale / bottom`` to 2 dp as a string, or None when there is nothing to divide."""
    if not bottom:
        return None
    value = Decimal(top) * scale / Decimal(bottom)
    return str(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def class_enrollments(term, **scope):
    return Enrollment.objects.filter(term=term, **scope).exclude(status=Enrollment.Status.WITHDRAWN)


def _closed(term):
    from academics.calendar import closed_dates

    return list(closed_dates(term.start_date, term.end_date))


def _assessed_students(term, student_ids=None):
    from assessment.models import TermResult

    rows = TermResult.objects.filter(term=term, is_assessed=True)
    if student_ids is not None:
        rows = rows.filter(student_id__in=student_ids)
    return set(rows.values_list('student_id', flat=True))


def _results_status(students, computed, published):
    if not computed:
        return 'not_computed'
    if not published:
        return 'computed'
    return 'published' if published >= students else 'part_published'


def _arm_stats(term, level_ids):
    """
    {arm_id: raw counts} for every arm of these classes, in a fixed number of
    queries. Counts, not rates, so arms can be added up into a class.
    """
    from assessment.models import TermResultSummary
    from attendance.models import DailyAttendance
    from attendance.services import _school_days_so_far, _term_mark_status

    so_far = _school_days_so_far(term)
    stats = {}
    arms = Arm.objects.filter(class_level_id__in=level_ids).order_by('class_level__order', 'name')
    for arm in arms:
        stats[arm.pk] = {
            'id': arm.pk, 'name': arm.name, 'level': arm.class_level_id, 'form_teacher': None,
            'students': 0, 'attended': 0, 'marked': 0, 'days_marked': 0, 'last_marked_date': None,
            'average_sum': Decimal('0'), 'average_count': 0, 'computed': 0, 'published': 0,
        }

    arm_of = {}
    for student_id, arm_id in class_enrollments(term, class_level_id__in=level_ids).values_list(
        'student_id', 'arm_id',
    ):
        if arm_id in stats and student_id not in arm_of:
            arm_of[student_id] = arm_id
            stats[arm_id]['students'] += 1

    for row in ClassTeacherAssignment.objects.filter(
        term=term, class_level_id__in=level_ids,
    ).select_related('teacher'):
        if row.arm_id in stats:
            stats[row.arm_id]['form_teacher'] = _person(row.teacher)

    marks = (
        DailyAttendance.objects.filter(term=term, class_level_id__in=level_ids)
        .exclude(date__in=_closed(term))
        .values('arm_id')
        .annotate(
            marked=Count('id'),
            attended=Count('id', filter=Q(status__in=ATTENDED)),
            days_marked=Count('date', distinct=True),
            last_marked_date=Max('date'),
        )
    )
    for row in marks:
        if row['arm_id'] in stats:
            stats[row.pop('arm_id')].update(row)

    assessed = _assessed_students(term, arm_of)
    for student_id, average, published in TermResultSummary.objects.filter(
        term=term, student_id__in=arm_of,
    ).values_list('student_id', 'overall_average', 'is_published'):
        arm = stats[arm_of[student_id]]
        arm['computed'] += 1
        arm['published'] += int(published)
        if student_id in assessed:
            arm['average_sum'] += average
            arm['average_count'] += 1

    for arm in stats.values():
        arm['register_status'] = _term_mark_status(
            enrolled=arm['students'], days_with_marks=arm['days_marked'], school_days_so_far=so_far,
        )
    return stats, so_far


def _totals(arms):
    def total(key):
        return sum(arm[key] for arm in arms)

    return {
        'students': total('students'),
        'attendance_rate': _ratio(total('attended'), total('marked'), 100),
        'average': _ratio(total('average_sum'), total('average_count')),
    }


def _arm_row(arm):
    return {
        'id': str(arm['id']),
        'name': arm['name'],
        'form_teacher': arm['form_teacher'],
        **_totals([arm]),
        'days_marked': arm['days_marked'],
        'last_marked_date': arm['last_marked_date'],
        'register_status': arm['register_status'],
        'results_status': _results_status(arm['students'], arm['computed'], arm['published']),
        'computed_count': arm['computed'],
        'published_count': arm['published'],
    }


def _missing_teachers(arms, listed, taught):
    """
    Listed subjects with no teacher in at least one arm that has students.
    An arm nobody is in yet needs no teachers, as on the setup checklist.
    """
    in_use = [arm['id'] for arm in arms if arm['students']]
    return {
        subject_id for subject_id in listed
        if any((arm_id, subject_id) not in taught for arm_id in in_use)
    }


def _term_payload(term):
    return {'id': str(term.pk), 'name': term.name, 'session_name': term.session.name}


def build_class_list(term):
    """Every class in school order, one row each."""
    levels = list(ClassLevel.objects.prefetch_related('subjects').order_by('order', 'name'))
    stats, _ = _arm_stats(term, [level.pk for level in levels])
    by_level = defaultdict(list)
    for arm in stats.values():
        by_level[arm['level']].append(arm)
    taught = set(ClassSubjectAssignment.objects.filter(term=term).values_list('arm_id', 'subject_id'))

    rows = []
    for level in levels:
        arms = by_level[level.pk]
        listed = [subject.pk for subject in level.subjects.all()]
        rows.append({
            'id': str(level.pk),
            'name': level.name,
            'arms': [{'id': str(arm['id']), 'name': arm['name']} for arm in arms],
            **_totals(arms),
            'arms_without_form_teacher': [
                arm['name'] for arm in arms if arm['students'] and arm['form_teacher'] is None
            ],
            'subject_count': len(listed),
            'subjects_without_teacher': len(_missing_teachers(arms, listed, taught)),
        })
    return {'term': _term_payload(term), 'classes': rows}


def _subject_rows(level, term, arms, listed):
    """The class's subjects, plus any taught or scored without being on its list."""
    from assessment.models import TermResult

    arm_ids = [arm['id'] for arm in arms]
    teachers = {
        (row.arm_id, row.subject_id): _person(row.teacher)
        for row in ClassSubjectAssignment.objects.filter(term=term, arm_id__in=arm_ids).select_related('teacher')
    }
    students = class_enrollments(term, class_level=level, arm_id__in=arm_ids).values('student_id')
    scores = defaultdict(list)
    for subject_id, score in TermResult.objects.filter(
        term=term, is_assessed=True, student_id__in=students,
    ).values_list('subject_id', 'computed_score'):
        scores[subject_id].append(score)

    missing = _missing_teachers(arms, listed, teachers)
    wanted = set(listed) | {subject_id for _, subject_id in teachers} | set(scores)
    rows = []
    for subject in Subject.objects.filter(pk__in=wanted).order_by('name'):
        marks = scores.get(subject.pk, [])
        rows.append({
            'id': str(subject.pk),
            'name': subject.name,
            'code': subject.code,
            'on_class_list': subject.pk in listed,
            'teachers': [
                {
                    'arm': str(arm['id']),
                    'arm_name': arm['name'],
                    'teacher': teachers.get((arm['id'], subject.pk)),
                    'missing': (
                        subject.pk in missing and bool(arm['students'])
                        and (arm['id'], subject.pk) not in teachers
                    ),
                }
                for arm in arms
            ],
            'average': _ratio(sum(marks), len(marks)),
            'lowest': str(min(marks)) if marks else None,
            'highest': str(max(marks)) if marks else None,
            'assessed_count': len(marks),
        })
    return rows, len(missing)


def build_class_overview(level, term, arm=None):
    """One class for a term; ``arm`` narrows everything but the arm choices."""
    stats, so_far = _arm_stats(term, [level.pk])
    arms = [row for row in stats.values() if arm is None or row['id'] == arm.pk]
    listed = set(level.subjects.values_list('pk', flat=True))
    subjects, missing = _subject_rows(level, term, arms, listed)
    return {
        'id': str(level.pk),
        'name': level.name,
        'term': _term_payload(term),
        'arm_choices': [{'id': str(row['id']), 'name': row['name']} for row in stats.values()],
        'school_days_so_far': so_far,
        'totals': {
            **_totals(arms),
            'subject_count': len(listed),
            'subjects_without_teacher': missing,
        },
        'arms': [_arm_row(row) for row in arms],
        'subjects': subjects,
    }


def student_rows(enrollments, term):
    """Attendance and results for one page of enrollments."""
    from assessment.models import TermResultSummary
    from attendance.models import DailyAttendance

    ids = [row.student_id for row in enrollments]
    marks = {
        row['student_id']: row
        for row in DailyAttendance.objects.filter(term=term, student_id__in=ids)
        .exclude(date__in=_closed(term))
        .values('student_id')
        .annotate(marked=Count('id'), attended=Count('id', filter=Q(status__in=ATTENDED)))
    }
    summaries = {row.student_id: row for row in TermResultSummary.objects.filter(term=term, student_id__in=ids)}
    assessed = _assessed_students(term, ids)

    rows = []
    for row in enrollments:
        attendance = marks.get(row.student_id)
        summary = summaries.get(row.student_id) if row.student_id in assessed else None
        rows.append({
            'id': str(row.student_id),
            'name': f'{row.student.last_name}, {row.student.first_name}',
            'admission_number': row.student.admission_number,
            'arm_name': row.arm.name,
            'attendance_rate': _ratio(attendance['attended'], attendance['marked'], 100) if attendance else None,
            'average': str(summary.overall_average) if summary else None,
            'position': summary.class_position if summary else None,
        })
    return rows
