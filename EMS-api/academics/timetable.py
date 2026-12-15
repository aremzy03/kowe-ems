"""
Timetable (item 14): bell schedules, class grids, clash checks, copy forward.

A slot is (term, arm, weekday, bell period) → subject. The teacher comes from
``ClassSubjectAssignment`` for that subject, class and term, so it is never
stored on the slot.

Clashes compare real clock times, not period numbers, because class levels
can follow different bell schedules: JSS 2nd period (8:40–9:20) and SSS 2nd
period (8:45–9:30) overlap.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from django.db import transaction

from academics.models import (
    Arm,
    BellPeriod,
    BellSchedule,
    ClassSubjectAssignment,
    SubjectPeriodTarget,
    Term,
    TimetableSlot,
)

DAYS = {1: 'Monday', 2: 'Tuesday', 3: 'Wednesday', 4: 'Thursday', 5: 'Friday'}
MAX_LESSONS_A_DAY = 6


class TimetableError(Exception):
    """A plain-English reason a lesson can't be placed."""


def person(user) -> str:
    if user is None:
        return ''
    return f'{user.first_name} {user.last_name}'.strip() or user.email


def hhmm(t) -> str:
    return t.strftime('%H:%M')


def span(period) -> str:
    return f'{hhmm(period.start_time)}–{hhmm(period.end_time)}'


def class_name(arm) -> str:
    return f'{arm.class_level.name} {arm.name}'


def overlaps(a: BellPeriod, b: BellPeriod) -> bool:
    return a.start_time < b.end_time and b.start_time < a.end_time


# ---------------------------------------------------------------------------
# Which bell schedule a class uses
# ---------------------------------------------------------------------------


def schedule_for_level(class_level) -> BellSchedule | None:
    if class_level.bell_schedule_id:
        return class_level.bell_schedule
    return BellSchedule.objects.order_by('name').first()


def schedule_for_grid(term, arm) -> BellSchedule | None:
    """
    The schedule this class's grid uses this term. Lessons already placed
    keep their own schedule, so a past term still reads correctly after a
    class level moves to new bell times.
    """
    slot = (
        TimetableSlot.objects.filter(term=term, arm=arm)
        .select_related('period__schedule')
        .first()
    )
    if slot is not None:
        return slot.period.schedule
    return schedule_for_level(arm.class_level)


# ---------------------------------------------------------------------------
# Teachers
# ---------------------------------------------------------------------------


def teacher_map(term) -> dict[tuple, Any]:
    """(subject, class level, arm) → teacher user, for one term."""
    return {
        (a.subject_id, a.class_level_id, a.arm_id): a.teacher
        for a in ClassSubjectAssignment.objects.filter(term=term).select_related('teacher')
    }


def term_slots(term):
    return list(
        TimetableSlot.objects.filter(term=term)
        .select_related('period', 'subject', 'arm__class_level')
    )


def _teacher_of(slot, teachers):
    return teachers.get((slot.subject_id, slot.class_level_id, slot.arm_id))


def find_clash(*, slot_like, teacher, slots, teachers):
    """
    Another lesson the same teacher has at an overlapping time that day, or
    None. ``slot_like`` has ``weekday``, ``period`` and ``arm_id``.
    """
    if teacher is None:
        return None
    for other in slots:
        if other.weekday != slot_like.weekday or other.arm_id == slot_like.arm_id:
            continue
        if not overlaps(other.period, slot_like.period):
            continue
        other_teacher = _teacher_of(other, teachers)
        if other_teacher is not None and other_teacher.pk == teacher.pk:
            return other
    return None


def clash_message(teacher, other) -> str:
    return (
        f'{person(teacher)} teaches {class_name(other.arm)} {other.subject.name} '
        f'{span(other.period)} on {DAYS[other.weekday]}.'
    )


# ---------------------------------------------------------------------------
# Placing a lesson
# ---------------------------------------------------------------------------


class _Probe:
    def __init__(self, weekday, period, arm_id):
        self.weekday, self.period, self.arm_id = weekday, period, arm_id


def place_lesson(*, term: Term, arm: Arm, weekday: int, period: BellPeriod, subject) -> TimetableSlot | None:
    """
    Put ``subject`` in a cell, or clear it when ``subject`` is None.
    Raises ``TimetableError`` for anything the spec blocks.
    """
    if weekday not in DAYS:
        raise TimetableError('Lessons run Monday to Friday.')
    schedule = schedule_for_grid(term, arm)
    if schedule is None or period.schedule_id != schedule.pk:
        raise TimetableError(f'That period is not on {class_name(arm)}’s bell times.')
    if period.kind != BellPeriod.Kind.LESSON:
        raise TimetableError(f'{period.label} is a break, not a lesson.')

    with transaction.atomic():
        existing = (
            TimetableSlot.objects.select_for_update()
            .filter(term=term, arm=arm, weekday=weekday, period=period)
            .first()
        )
        if subject is None:
            if existing is not None:
                existing.delete()
            return None
        assignment = (
            ClassSubjectAssignment.objects.select_related('teacher')
            .filter(term=term, subject=subject, class_level_id=arm.class_level_id, arm=arm)
            .first()
        )
        if assignment is None:
            raise TimetableError(
                f'No teacher takes {subject.name} in {class_name(arm)} this term. '
                'Assign one on the Assignments page first.'
            )
        teachers = teacher_map(term)
        other = find_clash(
            slot_like=_Probe(weekday, period, arm.pk),
            teacher=assignment.teacher,
            slots=term_slots(term),
            teachers=teachers,
        )
        if other is not None:
            raise TimetableError(clash_message(assignment.teacher, other))
        if existing is not None:
            existing.subject = subject
            existing.save(update_fields=['subject'])
            return existing
        return TimetableSlot.objects.create(
            term=term, class_level_id=arm.class_level_id, arm=arm,
            weekday=weekday, period=period, subject=subject,
        )


# ---------------------------------------------------------------------------
# Read models
# ---------------------------------------------------------------------------


def _term_payload(term):
    return {'id': str(term.pk), 'name': term.name, 'session': term.session.name}


def _periods_payload(schedule):
    if schedule is None:
        return []
    return [
        {
            'id': str(p.pk),
            'label': p.label,
            'start': hhmm(p.start_time),
            'end': hhmm(p.end_time),
            'kind': p.kind,
        }
        for p in schedule.periods.all()
    ]


def _daily_loads(slots, teachers):
    """teacher id → {weekday: lessons}"""
    loads: dict[Any, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for slot in slots:
        teacher = _teacher_of(slot, teachers)
        if teacher is not None:
            loads[teacher.pk][slot.weekday] += 1
    return loads


def class_grid(*, term: Term, arm: Arm) -> dict[str, Any]:
    schedule = schedule_for_grid(term, arm)
    teachers = teacher_map(term)
    slots = term_slots(term)
    mine = [s for s in slots if s.arm_id == arm.pk]

    cells = []
    clashes = 0
    for slot in mine:
        teacher = _teacher_of(slot, teachers)
        other = find_clash(slot_like=slot, teacher=teacher, slots=slots, teachers=teachers)
        clashes += other is not None
        cells.append(
            {
                'weekday': slot.weekday,
                'period': str(slot.period_id),
                'subject': str(slot.subject_id),
                'subject_name': slot.subject.name,
                'subject_code': slot.subject.code,
                'teacher': str(teacher.pk) if teacher else None,
                'teacher_name': person(teacher) if teacher else '',
                'clash': clash_message(teacher, other) if other is not None else None,
            }
        )

    targets = {
        t.subject_id: t.periods_per_week
        for t in SubjectPeriodTarget.objects.filter(class_level_id=arm.class_level_id)
    }
    placed = defaultdict(int)
    for slot in mine:
        placed[slot.subject_id] += 1
    assignments = (
        ClassSubjectAssignment.objects.filter(term=term, class_level_id=arm.class_level_id, arm=arm)
        .select_related('subject', 'teacher')
        .order_by('subject__name')
    )
    subjects = []
    warnings = []
    for a in assignments:
        target = targets.get(a.subject_id)
        count = placed.get(a.subject_id, 0)
        subjects.append(
            {
                'subject': str(a.subject_id),
                'name': a.subject.name,
                'code': a.subject.code,
                'teacher': str(a.teacher_id),
                'teacher_name': person(a.teacher),
                'placed': count,
                'target': target,
            }
        )
        if target is not None and count != target:
            warnings.append(f'{a.subject.name}: {count} of {target} lessons a week.')

    loads = _daily_loads(slots, teachers)
    seen = set()
    for a in assignments:
        if a.teacher_id in seen:
            continue
        seen.add(a.teacher_id)
        for day, n in sorted(loads.get(a.teacher_id, {}).items()):
            if n > MAX_LESSONS_A_DAY:
                warnings.append(f'{person(a.teacher)} has {n} lessons on {DAYS[day]}.')
    if clashes:
        warnings.insert(
            0,
            f'{clashes} {"lesson clashes" if clashes == 1 else "lessons clash"} with another class. '
            'A teacher assignment changed after they were placed.',
        )

    return {
        'term': _term_payload(term),
        'class': {'class_level': str(arm.class_level_id), 'arm': str(arm.pk), 'name': class_name(arm)},
        'schedule': {'id': str(schedule.pk), 'name': schedule.name} if schedule else None,
        'days': [{'n': n, 'name': name} for n, name in DAYS.items()],
        'periods': _periods_payload(schedule),
        'cells': cells,
        'subjects': subjects,
        'warnings': warnings,
    }


def teacher_week(*, term: Term, teacher) -> dict[str, Any]:
    teachers = teacher_map(term)
    slots = term_slots(term)
    lessons = []
    for slot in slots:
        t = _teacher_of(slot, teachers)
        if t is None or t.pk != teacher.pk:
            continue
        other = find_clash(slot_like=slot, teacher=t, slots=slots, teachers=teachers)
        lessons.append(
            {
                'weekday': slot.weekday,
                'start': hhmm(slot.period.start_time),
                'end': hhmm(slot.period.end_time),
                'period_label': slot.period.label,
                'class_name': class_name(slot.arm),
                'arm': str(slot.arm_id),
                'subject_name': slot.subject.name,
                'subject_code': slot.subject.code,
                'clash': other is not None,
            }
        )
    lessons.sort(key=lambda r: (r['weekday'], r['start'], r['class_name']))
    per_day = [sum(1 for r in lessons if r['weekday'] == n) for n in DAYS]
    return {
        'term': _term_payload(term),
        'teacher': {'id': str(teacher.pk), 'name': person(teacher)},
        'days': [{'n': n, 'name': name} for n, name in DAYS.items()],
        'lessons': lessons,
        'per_day': per_day,
        'total': len(lessons),
    }


def teachers_overview(*, term: Term) -> list[dict[str, Any]]:
    teachers = teacher_map(term)
    loads = _daily_loads(term_slots(term), teachers)
    people = {t.pk: t for t in teachers.values()}
    rows = []
    for pk, teacher in people.items():
        per_day = [loads.get(pk, {}).get(n, 0) for n in DAYS]
        rows.append(
            {
                'teacher': str(pk),
                'name': person(teacher),
                'per_day': per_day,
                'total': sum(per_day),
                'overloaded': [DAYS[n] for n, c in zip(DAYS, per_day) if c > MAX_LESSONS_A_DAY],
            }
        )
    rows.sort(key=lambda r: r['name'].lower())
    return rows


# ---------------------------------------------------------------------------
# Copy forward (item 14c)
# ---------------------------------------------------------------------------


def copy_timetable(*, source: Term, target: Term, arm: Arm | None = None) -> dict[str, Any]:
    """
    Copy lessons from ``source`` into ``target``. Cells already filled in
    the target are left alone. A lesson is skipped, with a reason, when the
    subject has no teacher in the target term, the class now follows other
    bell times, or it would clash.
    """
    source_slots = (
        TimetableSlot.objects.filter(term=source)
        .select_related('period__schedule', 'subject', 'arm__class_level', 'arm__class_level__bell_schedule')
        .order_by('arm__class_level__order', 'arm__class_level__name', 'arm__name', 'weekday', 'period__start_time')
    )
    if arm is not None:
        source_slots = source_slots.filter(arm=arm)
    teachers = teacher_map(target)
    existing = term_slots(target)
    filled = {(s.arm_id, s.weekday, s.period_id) for s in existing}
    busy = list(existing)
    schedules = {}
    created, skipped = [], []

    def skip(slot, reason):
        skipped.append(
            {
                'class_name': class_name(slot.arm),
                'day': DAYS[slot.weekday],
                'period': slot.period.label,
                'subject': slot.subject.name,
                'reason': reason,
            }
        )

    for slot in source_slots:
        if (slot.arm_id, slot.weekday, slot.period_id) in filled:
            continue
        if slot.arm_id not in schedules:
            schedules[slot.arm_id] = schedule_for_grid(target, slot.arm)
        schedule = schedules[slot.arm_id]
        if schedule is None or schedule.pk != slot.period.schedule_id:
            skip(slot, 'The class now follows different bell times.')
            continue
        teacher = teachers.get((slot.subject_id, slot.class_level_id, slot.arm_id))
        if teacher is None:
            skip(slot, f'No teacher takes {slot.subject.name} in {class_name(slot.arm)} this term.')
            continue
        other = find_clash(slot_like=slot, teacher=teacher, slots=busy, teachers=teachers)
        if other is not None:
            skip(slot, clash_message(teacher, other))
            continue
        new = TimetableSlot(
            term=target, class_level_id=slot.class_level_id, arm=slot.arm,
            weekday=slot.weekday, period=slot.period, subject=slot.subject,
        )
        created.append(new)
        busy.append(new)
        filled.add((slot.arm_id, slot.weekday, slot.period_id))
    TimetableSlot.objects.bulk_create(created)
    return {'created': len(created), 'skipped': skipped}
