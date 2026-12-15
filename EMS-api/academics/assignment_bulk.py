"""
Bulk tools for the assignments page.

``assign_subject_to_arms``: one teacher takes one subject in many classes.
``copy_term_assignments``: carry subject and form teachers over from another
term, the same copy rollover offers, without running a rollover.
Both add only what is missing and say what they left alone.
"""

from __future__ import annotations

from django.db import transaction

from academics.models import Arm, ClassSubjectAssignment


def _teacher_name(user):
    name = f'{user.first_name} {user.last_name}'.strip()
    return name or user.email


@transaction.atomic
def assign_subject_to_arms(*, teacher, subject, term, arm_ids, replace=False):
    """
    Returns ``{created: [label], skipped: [label], replaced: [label], taken: [message]}``.
    An arm already taught by someone else is reported in ``taken`` unless ``replace``.
    """
    arms = list(
        Arm.objects.filter(pk__in=arm_ids).select_related('class_level')
        .order_by('class_level__order', 'class_level__name', 'name')
    )
    existing = {
        row.arm_id: row
        for row in ClassSubjectAssignment.objects.select_for_update()
        .filter(term=term, subject=subject, arm__in=arms).select_related('teacher')
    }
    result = {'created': [], 'skipped': [], 'replaced': [], 'taken': []}
    for arm in arms:
        label = f'{arm.class_level.name} {arm.name}'
        row = existing.get(arm.pk)
        if row is None:
            ClassSubjectAssignment.objects.create(
                teacher=teacher, subject=subject, class_level=arm.class_level, arm=arm, term=term,
            )
            result['created'].append(label)
        elif row.teacher_id == teacher.pk:
            result['skipped'].append(label)
        elif replace:
            row.teacher = teacher
            row.save(update_fields=['teacher'])
            result['replaced'].append(label)
        else:
            result['taken'].append(f'{label} already has {_teacher_name(row.teacher)} for {subject.name}.')
    return result


@transaction.atomic
def copy_term_assignments(*, source, target, subject_teachers=True, form_teachers=True):
    """Copy what ``target`` lacks from ``source``. Returns counts of what was added and skipped."""
    from academics.rollover import _apply_copies, _plan_copies

    plan = _plan_copies(source, target, subject=subject_teachers, form=form_teachers, schemes=False)
    _apply_copies(plan, target)
    skipped = plan['_skipped']
    return {
        'subject_teachers': len(plan['subject_assignments']),
        'form_teachers': len(plan['form_teachers']),
        'already_there': skipped.get('subject_assignments_existing', 0) + skipped.get('form_teachers_existing', 0),
        'teacher_left': skipped.get('subject_assignments_inactive_teacher', 0)
        + skipped.get('form_teachers_inactive_teacher', 0),
    }
