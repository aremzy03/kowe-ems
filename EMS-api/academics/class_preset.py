"""
Standard Nigerian class structure (EMS-Onboarding-Playbook.md, D11 / Prompt 8).

``apply_preset(groups, arms)`` adds the class levels and arms that are
missing and leaves everything else alone, so running it twice is harmless.
Existing names match loosely ("JSS 1", "jss1" and "JSS1" are the same
class), so a school that typed its own classes doesn't get duplicates.
"""

from __future__ import annotations

import re

from django.db import transaction

from academics.models import Arm, ClassLevel

PRESET_GROUPS = {
    'nursery': ('Nursery', [f'Nursery {i}' for i in range(1, 3)]),
    'primary': ('Primary', [f'Primary {i}' for i in range(1, 7)]),
    'jss': ('Junior secondary', [f'JSS{i}' for i in range(1, 4)]),
    'ss': ('Senior secondary', [f'SS{i}' for i in range(1, 4)]),
}
PRESET_ARMS = ('A', 'B')


def _key(name):
    return re.sub(r'[\s.\-_]', '', name).lower()


@transaction.atomic
def apply_preset(groups, arms):
    """
    Returns ``{created_levels: [name], created_arms: [label], skipped: n}``
    where ``skipped`` counts class levels and arms that already existed.
    """
    levels = {_key(level.name): level for level in ClassLevel.objects.select_for_update()}
    created_levels, created_arms, skipped = [], [], 0
    for group in PRESET_GROUPS:
        if group not in groups:
            continue
        for name in PRESET_GROUPS[group][1]:
            level = levels.get(_key(name))
            if level is None:
                level = ClassLevel.objects.create(name=name)
                levels[_key(name)] = level
                created_levels.append(name)
            else:
                skipped += 1
            have = {_key(a) for a in level.arms.values_list('name', flat=True)}
            for arm in arms:
                if _key(arm) in have:
                    skipped += 1
                    continue
                Arm.objects.create(class_level=level, name=arm)
                created_arms.append(f'{level.name} {arm}')
    return {'created_levels': created_levels, 'created_arms': created_arms, 'skipped': skipped}
