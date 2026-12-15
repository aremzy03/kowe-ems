"""
The order class levels run in: Nursery 1 → Primary 6 → JSS1 → SS3.

``ClassLevel.order`` is what every list and rollover follows. A new class
goes where its name says it belongs (``school_rank``); the admin can move
classes afterwards (``reorder``), so an unusual name only lands in the wrong
place until someone drags it.
"""

from __future__ import annotations

import re

from django.db import transaction

# Checked in this order, so "jss" wins before "ss".
_SECTIONS = (
    (r'cr[eè]che|play\s*group|pre[\s-]*nursery|toddler', 0),
    (r'nursery|kindergarten|\bkg\b|reception', 1),
    (r'primary|basic|grade|\bpry\b', 2),
    (r'jss|junior', 3),
    (r'sss|\bss\b|ss\d|senior', 4),
)
_UNKNOWN_SECTION = 5


def school_rank(name):
    """(section, number, name) for a class name, e.g. 'JSS2' → (3, 2, 'jss2')."""
    text = (name or '').strip().lower()
    section = _UNKNOWN_SECTION
    for pattern, rank in _SECTIONS:
        if re.search(pattern, text):
            section = rank
            break
    number = re.search(r'\d+', text)
    return (section, int(number.group()) if number else 0, text)


def ordered_levels(queryset=None):
    from academics.models import ClassLevel

    qs = ClassLevel.objects.all() if queryset is None else queryset
    return list(qs.order_by('order', 'name'))


def _renumber(levels):
    from academics.models import ClassLevel

    changed = []
    for index, level in enumerate(levels, start=1):
        if level.order != index:
            level.order = index
            changed.append(level)
    if changed:
        ClassLevel.objects.bulk_update(changed, ['order'])


@transaction.atomic
def place_new_level(level):
    """Put a just-created level before the first class that ranks after it."""
    from academics.models import ClassLevel

    others = [
        other for other in ordered_levels(ClassLevel.objects.select_for_update())
        if other.pk != level.pk
    ]
    rank = school_rank(level.name)
    index = next(
        (i for i, other in enumerate(others) if school_rank(other.name) > rank),
        len(others),
    )
    _renumber(others[:index] + [level] + others[index:])


@transaction.atomic
def reorder(ids):
    """Set the order to ``ids``, which must name every class level once."""
    from academics.models import ClassLevel

    levels = {str(level.pk): level for level in ClassLevel.objects.select_for_update()}
    wanted = [str(i) for i in ids]
    if len(wanted) != len(set(wanted)) or set(wanted) != set(levels):
        raise ValueError('List every class exactly once.')
    _renumber([levels[i] for i in wanted])
    return ordered_levels()
