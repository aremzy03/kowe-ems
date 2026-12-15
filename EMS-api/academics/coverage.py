"""
Which classes still need teachers for a term.

A class's subjects are its class level's subject list (``ClassLevel.subjects``,
set on the academics page). Each arm needs a subject teacher for every one of
them. A class level with no list yet falls back to the old rule: covered once
the arm has any subject teacher at all.
"""

from __future__ import annotations

from collections import defaultdict

from academics.models import Arm, ClassSubjectAssignment, ClassTeacherAssignment


def subject_gaps(term, arm_keys):
    """
    ``arm_keys``: iterable of (class_level_id, arm_id).
    Returns {(class_level_id, arm_id): [missing subject name]}; an arm with no
    subject list and no teachers maps to [] (it is missing "subject teachers").
    Arms that are covered are left out.
    """
    keys = list(arm_keys)
    level_ids = {level_id for level_id, _ in keys}
    taught = defaultdict(set)
    for level_id, arm_id, subject_id in ClassSubjectAssignment.objects.filter(
        term=term, class_level_id__in=level_ids,
    ).values_list('class_level_id', 'arm_id', 'subject_id'):
        taught[(level_id, arm_id)].add(subject_id)

    takes = defaultdict(list)
    from academics.models import ClassLevel

    through = ClassLevel.subjects.through.objects.filter(classlevel_id__in=level_ids).select_related('subject')
    for row in through.order_by('subject__name'):
        takes[row.classlevel_id].append((row.subject_id, row.subject.name))

    gaps = {}
    for key in keys:
        level_id, _ = key
        needed = takes.get(level_id)
        if needed:
            missing = [name for subject_id, name in needed if subject_id not in taught[key]]
            if missing:
                gaps[key] = missing
        elif not taught[key]:
            gaps[key] = []
    return gaps


def form_teacher_gaps(term, arm_keys):
    with_form_teacher = set(
        ClassTeacherAssignment.objects.filter(term=term).values_list('class_level_id', 'arm_id')
    )
    return [key for key in arm_keys if key not in with_form_teacher]


def all_arm_keys():
    return [
        (arm.class_level_id, arm.pk)
        for arm in Arm.objects.select_related('class_level').order_by(
            'class_level__order', 'class_level__name', 'name',
        )
    ]
