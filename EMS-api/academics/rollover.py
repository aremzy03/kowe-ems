"""
Term rollover and end-of-year promotion.

One planner serves both:

* **Term rollover** — source and target terms are in the same session
  (1st → 2nd). Every active student continues in the same class and arm.
* **Promotion** — the target term is in a later session (3rd term → next
  session's 1st). Each source class maps to a destination class, or to
  ``None`` (graduate). Arms carry over by name; ``arm_map`` overrides when
  the destination class has no arm with that name.

Per-student exceptions: ``repeat`` (stay in the same class), ``withdraw``
(leaves; source enrollment marked withdrawn), ``graduate`` (source
enrollment marked graduated). Default ``promote`` follows the class map.

Optionally copies the source term's subject-teacher assignments, form
teachers and assessment schemes onto the target term. These belong to the
class, not the cohort, so they are copied class-for-class.

``plan_rollover(..., dry_run=True)`` writes nothing and returns the same
shape the real run returns, so the admin previews exactly what will happen.
Re-running is safe: students already enrolled in the target term are
skipped, as are assignments and schemes that already exist there.
"""

from __future__ import annotations

from collections import defaultdict

from django.core.exceptions import ValidationError
from django.db import transaction

from academics.models import (
    Arm,
    ClassLevel,
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Enrollment,
    Session,
    Term,
)

ACTIONS = ('promote', 'repeat', 'withdraw', 'graduate')
GRADUATE = 'graduate'


def _arm_lookup():
    """{class_level_id: {arm_name_lower: arm}}"""
    lookup = defaultdict(dict)
    for arm in Arm.objects.all():
        lookup[arm.class_level_id][arm.name.strip().lower()] = arm
    return lookup


def _validate_terms(source, target):
    if source.pk == target.pk:
        raise ValidationError({'target_term': 'Choose a different term to roll into.'})
    if target.start_date <= source.start_date:
        raise ValidationError(
            {'target_term': 'The target term must start after the source term.'}
        )
    same_session = source.session_id == target.session_id
    if not same_session and target.session.start_date <= source.session.start_date:
        raise ValidationError(
            {'target_term': 'Promotion must go into a later session.'}
        )
    return same_session


def _natural_key(name):
    """'SS10' sorts after 'SS9'; 'JSS3' before 'SS1'."""
    import re

    parts = re.split(r'(\d+)', name.strip().lower())
    return [int(p) if p.isdigit() else p for p in parts]


def suggested_next_class():
    """
    {class_level_id: next class_level_id or None} in natural name order.

    JSS1 → JSS2 → JSS3 → SS1 → SS2 → SS3 → graduate. Only a suggestion:
    the admin confirms or changes it before anything runs.
    """
    ordered = sorted(ClassLevel.objects.all(), key=lambda c: _natural_key(c.name))
    return {
        str(c.pk): (str(ordered[i + 1].pk) if i + 1 < len(ordered) else None)
        for i, c in enumerate(ordered)
    }


def _normalize_class_map(raw, source_class_ids, same_session, *, suggest=False):
    """
    ``raw``: list of {from, to (id or None for graduate), arm_map {src_arm: dst_arm}}.

    Term rollover defaults every class to itself. Promotion requires an
    entry for every class that has students.
    """
    by_id = {}
    for entry in raw or []:
        src = str(entry.get('from') or '')
        if not src:
            continue
        by_id[src] = {
            'to': str(entry['to']) if entry.get('to') else None,
            'arm_map': {str(k): str(v) for k, v in (entry.get('arm_map') or {}).items() if v},
        }
    result = {}
    missing = []
    suggestions = suggested_next_class() if (suggest and not same_session) else {}
    for class_id in source_class_ids:
        key = str(class_id)
        if key in by_id:
            result[key] = {**by_id[key], 'suggested': False}
        elif same_session:
            result[key] = {'to': key, 'arm_map': {}, 'suggested': False}
        elif suggest:
            result[key] = {'to': suggestions.get(key), 'arm_map': {}, 'suggested': True}
        else:
            missing.append(key)
    if missing:
        names = ClassLevel.objects.filter(pk__in=missing).values_list('name', flat=True)
        raise ValidationError(
            {'class_map': f'Choose where these classes go: {", ".join(sorted(names))}.'}
        )
    valid_targets = {str(pk) for pk in ClassLevel.objects.values_list('pk', flat=True)}
    for key, entry in result.items():
        if entry['to'] is not None and entry['to'] not in valid_targets:
            raise ValidationError({'class_map': 'Unknown destination class.'})
    return result


def plan_rollover(
    *,
    source_term: Term,
    target_term: Term,
    class_map=None,
    student_actions=None,
    copy_subject_assignments=True,
    copy_form_teachers=True,
    copy_assessment_schemes=True,
    copy_timetable=True,
    make_target_current=False,
    dry_run=True,
):
    same_session = _validate_terms(source_term, target_term)

    source_enrollments = list(
        Enrollment.objects.filter(term=source_term, status=Enrollment.Status.ACTIVE)
        .select_related('student', 'class_level', 'arm')
        .order_by('class_level__name', 'arm__name', 'student__last_name', 'student__first_name')
    )
    source_class_ids = sorted({e.class_level_id for e in source_enrollments}, key=str)
    # A preview fills unmapped classes with a suggestion; a run needs the
    # admin's full map.
    cmap = _normalize_class_map(class_map, source_class_ids, same_session, suggest=dry_run)
    actions = {str(k): v for k, v in (student_actions or {}).items()}
    for value in actions.values():
        if value not in ACTIONS:
            raise ValidationError({'student_actions': f'Unknown action {value!r}.'})

    arms = _arm_lookup()
    classes = {str(c.pk): c for c in ClassLevel.objects.all()}
    arm_by_id = {str(a.pk): a for a in Arm.objects.select_related('class_level')}
    already = set(
        Enrollment.objects.filter(term=target_term, status=Enrollment.Status.ACTIVE)
        .values_list('student_id', flat=True)
    )

    rows = []
    to_create = []
    to_mark = {Enrollment.Status.GRADUATED: [], Enrollment.Status.WITHDRAWN: []}
    conflicts = []
    class_summary = {}

    for enrollment in source_enrollments:
        student = enrollment.student
        src_class = str(enrollment.class_level_id)
        action = actions.get(str(student.pk), 'promote')
        mapping = cmap[src_class]
        row = {
            'student': str(student.pk),
            'name': f'{student.last_name}, {student.first_name}',
            'admission_number': student.admission_number,
            'from_class': src_class,
            'from_class_name': enrollment.class_level.name,
            'from_arm_name': enrollment.arm.name,
            'action': action,
            'to_class_name': None,
            'to_arm_name': None,
            'outcome': None,
            'detail': '',
        }
        summary = class_summary.setdefault(
            src_class,
            {
                'from_class': src_class,
                'from_class_name': enrollment.class_level.name,
                'to_class': mapping['to'],
                'to_class_name': classes[mapping['to']].name if mapping['to'] else 'Graduate',
                'suggested': mapping.get('suggested', False),
                'students': 0,
                'arms': {},
            },
        )
        summary['students'] += 1
        arm_entry = summary['arms'].setdefault(
            str(enrollment.arm_id),
            {'from_arm': str(enrollment.arm_id), 'from_arm_name': enrollment.arm.name,
             'to_arm': None, 'to_arm_name': None, 'students': 0},
        )
        arm_entry['students'] += 1

        if action == 'withdraw':
            row['outcome'] = 'withdraw'
            to_mark[Enrollment.Status.WITHDRAWN].append(enrollment.pk)
            rows.append(row)
            continue

        if action == 'repeat':
            dest_class = src_class
        elif action == GRADUATE:
            dest_class = None
        else:
            dest_class = mapping['to']

        if dest_class is None:
            row['outcome'] = 'graduate'
            to_mark[Enrollment.Status.GRADUATED].append(enrollment.pk)
            rows.append(row)
            continue

        dest_class_obj = classes[dest_class]
        row['to_class_name'] = dest_class_obj.name
        if dest_class == src_class:
            dest_arm = enrollment.arm
        else:
            override = mapping['arm_map'].get(str(enrollment.arm_id))
            dest_arm = arm_by_id.get(override) if override else None
            if dest_arm is not None and str(dest_arm.class_level_id) != dest_class:
                dest_arm = None
            if dest_arm is None:
                dest_arm = arms[dest_class_obj.pk].get(enrollment.arm.name.strip().lower())
        if action == 'promote' and dest_class != src_class:
            arm_entry['to_arm'] = str(dest_arm.pk) if dest_arm else None
            arm_entry['to_arm_name'] = dest_arm.name if dest_arm else None
        if dest_arm is None:
            row['outcome'] = 'conflict'
            row['detail'] = (
                f'{dest_class_obj.name} has no arm {enrollment.arm.name}. '
                'Map the arm or add it under Academics.'
            )
            conflicts.append(
                f'{enrollment.class_level.name} {enrollment.arm.name} → '
                f'{dest_class_obj.name}: no arm {enrollment.arm.name}.'
            )
            rows.append(row)
            continue
        row['to_arm_name'] = dest_arm.name

        if student.pk in already:
            row['outcome'] = 'already_enrolled'
            row['detail'] = 'Already enrolled in the target term; left as it is.'
            rows.append(row)
            continue

        row['outcome'] = 'enroll'
        to_create.append(
            Enrollment(
                student=student,
                class_level=dest_class_obj,
                arm=dest_arm,
                session=target_term.session,
                term=target_term,
                status=Enrollment.Status.ACTIVE,
            )
        )
        rows.append(row)

    copies = _plan_copies(
        source_term, target_term,
        subject=copy_subject_assignments, form=copy_form_teachers, schemes=copy_assessment_schemes,
        timetable=copy_timetable,
    )

    totals = defaultdict(int)
    for row in rows:
        totals[row['outcome']] += 1
    result = {
        'mode': 'term' if same_session else 'promotion',
        'source_term': _term_label(source_term),
        'target_term': _term_label(target_term),
        'classes': [
            {**c, 'arms': list(c['arms'].values())}
            for c in sorted(class_summary.values(), key=lambda c: c['from_class_name'])
        ],
        'students': rows,
        'totals': {
            'students': len(rows),
            'enroll': totals['enroll'],
            'already_enrolled': totals['already_enrolled'],
            'graduate': totals['graduate'],
            'withdraw': totals['withdraw'],
            'conflict': totals['conflict'],
        },
        'copies': {key: len(value) for key, value in copies.items() if not key.startswith('_')},
        'copies_skipped': copies['_skipped'],
        'conflicts': sorted(set(conflicts)),
        'make_target_current': bool(make_target_current),
        'applied': False,
    }
    if dry_run:
        return result
    if conflicts:
        raise ValidationError({'detail': 'Resolve the arm conflicts before running.', 'conflicts': result['conflicts']})

    with transaction.atomic():
        Enrollment.objects.bulk_create(to_create)
        for status, ids in to_mark.items():
            if ids:
                Enrollment.objects.filter(pk__in=ids).update(status=status)
        _apply_copies(copies, target_term)
        if copies.get('_timetable_result'):
            result['timetable_skipped'] = copies['_timetable_result']['skipped']
        if make_target_current:
            Term.objects.exclude(pk=target_term.pk).update(is_active=False)
            Term.objects.filter(pk=target_term.pk).update(is_active=True)
            Session.objects.exclude(pk=target_term.session_id).update(is_active=False)
            Session.objects.filter(pk=target_term.session_id).update(is_active=True)
    result['applied'] = True
    return result


def _term_label(term):
    return {'id': str(term.pk), 'name': term.name, 'session': term.session.name}


def _active_teacher_ids():
    from memberships.models import SchoolMembership

    return set(
        SchoolMembership.objects.filter(
            role=SchoolMembership.Role.TEACHER, is_active=True,
        ).values_list('user_id', flat=True)
    )


def _plan_copies(source, target, *, subject, form, schemes, timetable=False):
    from assessment.models import AssessmentComponent

    plan = {'subject_assignments': [], 'form_teachers': [], 'assessment_schemes': [], '_skipped': {}}
    skipped = defaultdict(int)
    teachers = _active_teacher_ids()
    if subject:
        existing = set(
            ClassSubjectAssignment.objects.filter(term=target)
            .values_list('subject_id', 'class_level_id', 'arm_id')
        )
        for row in ClassSubjectAssignment.objects.filter(term=source):
            key = (row.subject_id, row.class_level_id, row.arm_id)
            if key in existing:
                skipped['subject_assignments_existing'] += 1
            elif row.teacher_id not in teachers:
                skipped['subject_assignments_inactive_teacher'] += 1
            else:
                plan['subject_assignments'].append(row)
    if form:
        existing = set(
            ClassTeacherAssignment.objects.filter(term=target).values_list('class_level_id', 'arm_id')
        )
        for row in ClassTeacherAssignment.objects.filter(term=source):
            key = (row.class_level_id, row.arm_id)
            if key in existing:
                skipped['form_teachers_existing'] += 1
            elif row.teacher_id not in teachers:
                skipped['form_teachers_inactive_teacher'] += 1
            else:
                plan['form_teachers'].append(row)
    if schemes:
        from assessment.models import WEIGHT_TOTAL_REQUIRED, scheme_weight_sum

        existing = set(
            AssessmentComponent.objects.filter(term=target).values_list('subject_id', 'class_level_id')
        )
        pairs = {
            (c.subject, c.class_level)
            for c in AssessmentComponent.objects.filter(term=source).select_related(
                'subject', 'class_level',
            )
        }
        for subject, class_level in sorted(pairs, key=lambda p: (p[1].name, p[0].name)):
            if (subject.pk, class_level.pk) in existing:
                skipped['assessment_schemes_existing'] += 1
            elif scheme_weight_sum(
                subject_id=subject.pk, class_level_id=class_level.pk, term_id=source.pk,
            ) != WEIGHT_TOTAL_REQUIRED:
                # An incomplete source scheme cannot be cloned; report it.
                skipped['assessment_schemes_incomplete'] += 1
            else:
                plan['assessment_schemes'].append((subject, class_level))
    if timetable:
        from academics.models import TimetableSlot

        # Copied after the subject assignments, so the teachers exist in the
        # target term. Lessons that can't be copied are reported on apply.
        plan['timetable_lessons'] = list(
            TimetableSlot.objects.filter(term=source).exclude(
                arm_id__in=TimetableSlot.objects.filter(term=target).values('arm_id'),
            ).values_list('pk', flat=True)
        )
    plan['_timetable'] = timetable
    plan['_skipped'] = dict(skipped)
    plan['_source'] = source
    return plan


def _apply_copies(plan, target):
    from assessment.services import clone_scheme

    ClassSubjectAssignment.objects.bulk_create(
        ClassSubjectAssignment(
            teacher_id=row.teacher_id, subject_id=row.subject_id,
            class_level_id=row.class_level_id, arm_id=row.arm_id, term=target,
        )
        for row in plan['subject_assignments']
    )
    ClassTeacherAssignment.objects.bulk_create(
        ClassTeacherAssignment(
            teacher_id=row.teacher_id, class_level_id=row.class_level_id,
            arm_id=row.arm_id, term=target,
        )
        for row in plan['form_teachers']
    )
    if plan.get('_timetable'):
        from academics.timetable import copy_timetable

        plan['_timetable_result'] = copy_timetable(source=plan['_source'], target=target)
    for subject, class_level in plan['assessment_schemes']:
        clone_scheme(
            source_subject=subject,
            source_class_level=class_level,
            source_term=plan['_source'],
            target_subject=subject,
            target_class_level=class_level,
            target_term=target,
        )
