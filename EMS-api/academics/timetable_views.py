"""
Timetable endpoints (item 14).

Bell schedules (GET any member; changes admin only)
  GET    /api/academics/bell-schedules/
  POST   /api/academics/bell-schedules/                 {name, periods}
  PUT    /api/academics/bell-schedules/<id>/            {name, periods}
  DELETE /api/academics/bell-schedules/<id>/
  PUT    /api/academics/bell-schedules/levels/          {class_level, schedule}

Timetables
  GET  /api/academics/timetable/?term=&arm=             admin; teacher of the class; parent with ?student=
  PUT  /api/academics/timetable/cell/                   admin {term, arm, weekday, period, subject|null}
  GET  /api/academics/timetable/teacher/?term=&teacher= teacher (own only) or admin
  GET  /api/academics/timetable/teachers/?term=         admin: lessons per day per teacher
  POST /api/academics/timetable/copy/                   admin {source_term, target_term, arm?}
  PUT  /api/academics/timetable/targets/                admin {class_level, subject, periods_per_week|null}
  GET  /api/academics/timetable/pdf/?term=&arm=|&teacher=|&all=1|&student=
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import (
    Arm,
    BellPeriod,
    BellSchedule,
    ClassLevel,
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Enrollment,
    Subject,
    SubjectPeriodTarget,
    Term,
    TimetableSlot,
)
from academics.parent_access import parent_has_link_to_student
from academics.timetable import (
    DAYS,
    TimetableError,
    class_grid,
    class_name,
    copy_timetable,
    hhmm,
    place_lesson,
    schedule_for_level,
    teacher_week,
    teachers_overview,
)
from accounts.throttles import ReportCardThrottle
from memberships.models import SchoolMembership
from memberships.permissions import IsSchoolAdmin, IsSchoolMember, resolve_request_membership

User = get_user_model()
Role = SchoolMembership.Role


def _role(request):
    membership = resolve_request_membership(request)
    return membership.role if membership else None


def _bad(message, status=400):
    return Response({'detail': message}, status=status)


def _term(raw):
    if raw:
        return Term.objects.select_related('session').filter(pk=raw).first()
    return Term.objects.select_related('session').filter(is_active=True).first()


def _arm(raw):
    if not raw:
        return None
    return Arm.objects.select_related('class_level', 'class_level__bell_schedule').filter(pk=raw).first()


def _teaches(user, term, arm) -> bool:
    return (
        ClassSubjectAssignment.objects.filter(teacher=user, term=term, arm=arm).exists()
        or ClassTeacherAssignment.objects.filter(teacher=user, term=term, arm=arm).exists()
    )


def _resolve_class(request, term):
    """
    The arm this caller may see, or (None, Response) explaining why not.
    Parents pass ?student=; everyone else ?arm=.
    """
    role = _role(request)
    if role == Role.PARENT:
        student = request.query_params.get('student')
        if not student or not parent_has_link_to_student(request.user, student):
            return None, _bad('Not found.', 404)
        enrollment = (
            Enrollment.objects.filter(student_id=student, term=term)
            .exclude(status=Enrollment.Status.WITHDRAWN)
            .select_related('arm__class_level')
            .first()
        )
        if enrollment is None:
            return None, _bad('Your child is not in a class this term.', 404)
        return enrollment.arm, None
    arm = _arm(request.query_params.get('arm'))
    if arm is None:
        return None, _bad('Choose a class.')
    if role == Role.ADMIN:
        return arm, None
    if role == Role.TEACHER and _teaches(request.user, term, arm):
        return arm, None
    return None, _bad('Not found.', 404)


# ---------------------------------------------------------------------------
# Bell schedules
# ---------------------------------------------------------------------------


class PeriodSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False, allow_null=True)
    label = serializers.CharField(max_length=30, trim_whitespace=True)
    start = serializers.TimeField(format='%H:%M', input_formats=['%H:%M', '%H:%M:%S'])
    end = serializers.TimeField(format='%H:%M', input_formats=['%H:%M', '%H:%M:%S'])
    kind = serializers.ChoiceField(choices=BellPeriod.Kind.choices, default=BellPeriod.Kind.LESSON)


class ScheduleSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60, trim_whitespace=True)
    periods = PeriodSerializer(many=True)

    def validate_periods(self, periods):
        if not any(p['kind'] == BellPeriod.Kind.LESSON for p in periods):
            raise serializers.ValidationError('Add at least one lesson period.')
        for p in periods:
            if p['start'] >= p['end']:
                raise serializers.ValidationError(f'{p["label"]}: the start time must be before the end time.')
        ordered = sorted(periods, key=lambda p: p['start'])
        for a, b in zip(ordered, ordered[1:]):
            if b['start'] < a['end']:
                raise serializers.ValidationError(
                    f'{a["label"]} ({hhmm(a["start"])}–{hhmm(a["end"])}) overlaps '
                    f'{b["label"]} ({hhmm(b["start"])}–{hhmm(b["end"])}).'
                )
        return ordered


def _schedules_payload():
    lessons = dict(
        TimetableSlot.objects.values('period_id').annotate(n=Count('id')).values_list('period_id', 'n')
    )
    schedules = list(BellSchedule.objects.prefetch_related('periods'))
    fallback = schedules[0].pk if schedules else None
    levels = list(ClassLevel.objects.order_by('order', 'name'))
    payload = []
    for s in schedules:
        periods = [
            {
                'id': str(p.pk),
                'label': p.label,
                'start': hhmm(p.start_time),
                'end': hhmm(p.end_time),
                'kind': p.kind,
                'lessons': lessons.get(p.pk, 0),
            }
            for p in s.periods.all()
        ]
        payload.append(
            {
                'id': str(s.pk),
                'name': s.name,
                'periods': periods,
                'lessons': sum(p['lessons'] for p in periods),
                'class_levels': [
                    {'id': str(level.pk), 'name': level.name}
                    for level in levels
                    if (level.bell_schedule_id or fallback) == s.pk
                ],
            }
        )
    return {
        'schedules': payload,
        'levels': [
            {'id': str(level.pk), 'name': level.name, 'schedule': str(level.bell_schedule_id or fallback or '')}
            for level in levels
        ],
    }


def _save_periods(schedule, periods):
    """Replace a schedule's periods, keeping ids so placed lessons stay put."""
    current = {p.pk: p for p in schedule.periods.all()}
    keep = {p['id'] for p in periods if p.get('id')}
    removing = [p for pk, p in current.items() if pk not in keep]
    for period in removing:
        n = period.slots.count()
        if n:
            raise TimetableError(
                f'{period.label} has {n} {"lesson" if n == 1 else "lessons"} on timetables. '
                'Clear them before removing the period.'
            )
    for period in removing:
        period.delete()
    for p in periods:
        row = current.get(p.get('id')) if p.get('id') else None
        if p.get('id') and row is None:
            raise TimetableError('A period in the list is not part of this schedule.')
        if row is None:
            row = BellPeriod(schedule=schedule)
        if row.pk and row.kind == BellPeriod.Kind.LESSON and p['kind'] == BellPeriod.Kind.BREAK and row.slots.exists():
            raise TimetableError(f'{row.label} has lessons on timetables, so it can’t become a break.')
        row.label, row.start_time, row.end_time, row.kind = p['label'], p['start'], p['end'], p['kind']
        row.save()


class BellScheduleListView(APIView):
    permission_classes = [IsSchoolMember]

    def get(self, request, *args, **kwargs):
        return Response(_schedules_payload())

    def post(self, request, *args, **kwargs):
        if _role(request) != Role.ADMIN:
            return _bad('Only a school admin can change bell times.', 403)
        serializer = ScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        name = serializer.validated_data['name']
        if BellSchedule.objects.filter(name__iexact=name).exists():
            return _bad(f'There is already a schedule called “{name}”.')
        with transaction.atomic():
            schedule = BellSchedule.objects.create(name=name)
            _save_periods(schedule, serializer.validated_data['periods'])
        return Response(_schedules_payload(), status=201)


class BellScheduleDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    def put(self, request, pk, *args, **kwargs):
        schedule = BellSchedule.objects.filter(pk=pk).first()
        if schedule is None:
            return _bad('Not found.', 404)
        serializer = ScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        name = serializer.validated_data['name']
        if BellSchedule.objects.filter(name__iexact=name).exclude(pk=pk).exists():
            return _bad(f'There is already a schedule called “{name}”.')
        try:
            with transaction.atomic():
                schedule.name = name
                schedule.save(update_fields=['name'])
                _save_periods(schedule, serializer.validated_data['periods'])
        except TimetableError as exc:
            return _bad(str(exc))
        return Response(_schedules_payload())

    def delete(self, request, pk, *args, **kwargs):
        schedule = BellSchedule.objects.filter(pk=pk).first()
        if schedule is None:
            return _bad('Not found.', 404)
        if BellSchedule.objects.count() == 1:
            return _bad('The school needs at least one bell schedule.')
        if ClassLevel.objects.filter(bell_schedule=schedule).exists():
            return _bad('Move its class levels to another schedule first.')
        if TimetableSlot.objects.filter(period__schedule=schedule).exists():
            return _bad('Lessons on timetables use these bell times. Clear them first.')
        schedule.delete()
        return Response(_schedules_payload())


class LevelScheduleView(APIView):
    permission_classes = [IsSchoolAdmin]

    def put(self, request, *args, **kwargs):
        level = ClassLevel.objects.filter(pk=request.data.get('class_level')).first()
        schedule = BellSchedule.objects.filter(pk=request.data.get('schedule')).first()
        if level is None or schedule is None:
            return _bad('Choose a class level and a schedule.')
        current = schedule_for_level(level)
        if current is not None and current.pk != schedule.pk:
            today = timezone.localdate()
            n = TimetableSlot.objects.filter(
                class_level=level, term__end_date__gte=today, period__schedule=current,
            ).count()
            if n:
                return _bad(
                    f'{level.name} has {n} lessons placed on {current.name} times this term or later. '
                    'Clear its timetable before moving it to other bell times.'
                )
        level.bell_schedule = schedule
        level.save(update_fields=['bell_schedule'])
        return Response(_schedules_payload())


# ---------------------------------------------------------------------------
# Timetables
# ---------------------------------------------------------------------------


class TimetableView(APIView):
    permission_classes = [IsSchoolMember]

    def get(self, request, *args, **kwargs):
        if _role(request) == Role.BURSAR:
            return _bad('Not found.', 404)
        term = _term(request.query_params.get('term'))
        if term is None:
            return _bad('No current term.', 404)
        arm, error = _resolve_class(request, term)
        if error is not None:
            return error
        data = class_grid(term=term, arm=arm)
        data['editable'] = _role(request) == Role.ADMIN
        return Response(data)


class CellSerializer(serializers.Serializer):
    term = serializers.PrimaryKeyRelatedField(queryset=Term.objects.all())
    arm = serializers.PrimaryKeyRelatedField(queryset=Arm.objects.select_related('class_level'))
    weekday = serializers.IntegerField(min_value=1, max_value=5)
    period = serializers.PrimaryKeyRelatedField(queryset=BellPeriod.objects.all())
    subject = serializers.PrimaryKeyRelatedField(queryset=Subject.objects.all(), allow_null=True)


class TimetableCellView(APIView):
    permission_classes = [IsSchoolAdmin]

    def put(self, request, *args, **kwargs):
        serializer = CellSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            place_lesson(term=d['term'], arm=d['arm'], weekday=d['weekday'], period=d['period'], subject=d['subject'])
        except TimetableError as exc:
            return _bad(str(exc))
        return Response(class_grid(term=d['term'], arm=d['arm']) | {'editable': True})


class TeacherTimetableView(APIView):
    permission_classes = [IsSchoolMember]

    def get(self, request, *args, **kwargs):
        role = _role(request)
        term = _term(request.query_params.get('term'))
        if term is None:
            return _bad('No current term.', 404)
        if role == Role.TEACHER:
            teacher = request.user
        elif role == Role.ADMIN:
            teacher = User.objects.filter(pk=request.query_params.get('teacher')).first()
            if teacher is None:
                return _bad('Choose a teacher.')
        else:
            return _bad('Not found.', 404)
        return Response(teacher_week(term=term, teacher=teacher))


class TeachersOverviewView(APIView):
    permission_classes = [IsSchoolAdmin]

    def get(self, request, *args, **kwargs):
        term = _term(request.query_params.get('term'))
        if term is None:
            return _bad('No current term.', 404)
        return Response({'days': list(DAYS.values()), 'teachers': teachers_overview(term=term)})


class CopyTimetableView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request, *args, **kwargs):
        source = _term(request.data.get('source_term'))
        target = _term(request.data.get('target_term'))
        if source is None or target is None or source.pk == target.pk:
            return _bad('Choose two different terms.')
        arm = _arm(request.data.get('arm')) if request.data.get('arm') else None
        with transaction.atomic():
            result = copy_timetable(source=source, target=target, arm=arm)
        return Response(result)


class TargetView(APIView):
    permission_classes = [IsSchoolAdmin]

    def put(self, request, *args, **kwargs):
        level = ClassLevel.objects.filter(pk=request.data.get('class_level')).first()
        subject = Subject.objects.filter(pk=request.data.get('subject')).first()
        if level is None or subject is None:
            return _bad('Choose a class level and a subject.')
        raw = request.data.get('periods_per_week')
        if raw in (None, ''):
            SubjectPeriodTarget.objects.filter(class_level=level, subject=subject).delete()
            return Response({'periods_per_week': None})
        try:
            n = int(raw)
        except (TypeError, ValueError):
            return _bad('Enter a whole number of lessons a week.')
        if not 0 < n <= 40:
            return _bad('Enter between 1 and 40 lessons a week.')
        SubjectPeriodTarget.objects.update_or_create(
            class_level=level, subject=subject, defaults={'periods_per_week': n},
        )
        return Response({'periods_per_week': n})


# ---------------------------------------------------------------------------
# PDFs (item 14e)
# ---------------------------------------------------------------------------


def _grid_rows(grid):
    """Rows of (period, [cell or None per weekday]) for the class template."""
    cells = {(c['weekday'], c['period']): c for c in grid['cells']}
    return [
        {'period': p, 'cells': [cells.get((d['n'], p['id'])) for d in grid['days']]}
        for p in grid['periods']
    ]


def _render(pages, title, filename):
    from academics.school_profile import branding_context
    from documents.pdf import render_pdf

    html = render_to_string(
        'academics/timetable.html',
        {**branding_context(), 'pages': pages, 'title': title, 'generated_at': timezone.now()},
    )
    response = HttpResponse(render_pdf(html), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Cache-Control'] = 'no-store'
    return response


def _class_page(term, arm):
    grid = class_grid(term=term, arm=arm)
    return {'kind': 'class', 'heading': f'{grid["class"]["name"]} timetable', 'grid': grid, 'rows': _grid_rows(grid)}


def _safe(text):
    return ''.join(ch if ch.isalnum() else '-' for ch in text).strip('-')


class TimetablePDFView(APIView):
    permission_classes = [IsSchoolMember]
    throttle_classes = [ReportCardThrottle]

    def get(self, request, *args, **kwargs):
        role = _role(request)
        term = _term(request.query_params.get('term'))
        if term is None:
            return _bad('No current term.', 404)
        term_label = f'{term.session.name} {term.name} term'
        q = request.query_params
        if q.get('all'):
            if role != Role.ADMIN:
                return _bad('Not found.', 404)
            arms = (
                Arm.objects.filter(Q(timetable_slots__term=term) | Q(class_subject_assignments__term=term))
                .select_related('class_level', 'class_level__bell_schedule')
                .distinct()
                .order_by('class_level__order', 'class_level__name', 'name')
            )
            pages = [_class_page(term, arm) for arm in arms]
            if not pages:
                return _bad('No classes have subjects assigned this term.')
            return _render(pages, f'Timetables · {term_label}', f'timetables-{_safe(term_label)}.pdf')
        if q.get('teacher') or (role == Role.TEACHER and not q.get('arm')):
            if role == Role.TEACHER:
                teacher = request.user
            elif role == Role.ADMIN:
                teacher = User.objects.filter(pk=q.get('teacher')).first()
            else:
                return _bad('Not found.', 404)
            if teacher is None:
                return _bad('Choose a teacher.')
            week = teacher_week(term=term, teacher=teacher)
            by_day = [[lesson for lesson in week['lessons'] if lesson['weekday'] == d['n']] for d in week['days']]
            page = {'kind': 'teacher', 'heading': f'{week["teacher"]["name"]}: timetable', 'week': week, 'by_day': by_day}
            return _render([page], f'{week["teacher"]["name"]} · {term_label}', f'timetable-{_safe(week["teacher"]["name"])}-{_safe(term_label)}.pdf')
        if role == Role.BURSAR:
            return _bad('Not found.', 404)
        arm, error = _resolve_class(request, term)
        if error is not None:
            return error
        return _render(
            [_class_page(term, arm)],
            f'{class_name(arm)} · {term_label}',
            f'timetable-{_safe(class_name(arm))}-{_safe(term_label)}.pdf',
        )
