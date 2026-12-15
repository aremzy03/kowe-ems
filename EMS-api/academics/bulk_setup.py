"""
Bulk tools for the academics page: many subjects at once, one arm on many classes.

Both add only what is missing and say what they left alone, so running one
twice is harmless (the same rule as ``academics.class_preset``).
"""

from __future__ import annotations

from django.db import transaction

from academics.models import Arm, ClassLevel, Subject

MAX_ROWS = 200


def normalize_code(code):
    return (code or '').strip().upper()


def _name_key(name):
    return ' '.join((name or '').split()).lower()


@transaction.atomic
def add_subjects(rows):
    """
    ``rows``: [{code, name}]. Returns ``{created: [label], skipped: [label], conflicts: [message]}``.

    A row is skipped when a subject with the same code and name exists, and
    reported as a conflict when its code belongs to a different subject.
    """
    by_code = {s.code.upper(): s for s in Subject.objects.select_for_update()}
    by_name = {_name_key(s.name): s for s in by_code.values()}
    created, skipped, conflicts = [], [], []
    for row in rows:
        code, name = normalize_code(row.get('code')), ' '.join((row.get('name') or '').split())
        label = f'{code} {name}'
        owner = by_code.get(code)
        if owner is not None:
            if _name_key(owner.name) == _name_key(name):
                skipped.append(label)
            else:
                conflicts.append(f'{code} is already used by {owner.name}, so {name} was not added.')
            continue
        if _name_key(name) in by_name:
            skipped.append(f'{by_name[_name_key(name)].code} {name}')
            continue
        subject = Subject.objects.create(code=code, name=name)
        by_code[code] = subject
        by_name[_name_key(name)] = subject
        created.append(label)
    return {'created': created, 'skipped': skipped, 'conflicts': conflicts}


@transaction.atomic
def add_arm_to_levels(level_ids, arm_name):
    """Give each class an arm called ``arm_name``. Returns ``{created: [label], skipped: [label]}``."""
    name = arm_name.strip()
    levels = list(ClassLevel.objects.filter(pk__in=level_ids).order_by('order', 'name'))
    have = {
        (arm.class_level_id, arm.name.strip().lower())
        for arm in Arm.objects.filter(class_level__in=levels)
    }
    created, skipped = [], []
    for level in levels:
        label = f'{level.name} {name}'
        if (level.pk, name.lower()) in have:
            skipped.append(label)
            continue
        Arm.objects.create(class_level=level, name=name)
        created.append(label)
    return {'created': created, 'skipped': skipped}
