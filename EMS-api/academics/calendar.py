"""
School calendar: closed days and the number of school days in a term.

A term's school days are its weekdays (Mon–Fri between start and end)
minus the weekdays covered by holidays, mid-term breaks and closures.
``Term.total_school_days`` stays as a manual override: when an admin has
typed a number, that number is used and the calculated one is shown next
to it.

API:
  GET  /api/academics/calendar/?term=<id>          term view: school days, events, closed days
  GET  /api/academics/calendar-events/?from=&to=   entries overlapping a window (any member)
  POST/PATCH/DELETE /api/academics/calendar-events/[<id>/]   admin only
"""

from __future__ import annotations

from datetime import date, timedelta

from django.utils.dateparse import parse_date
from rest_framework import serializers, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import ActivityLog, CalendarEvent, Term
from memberships.permissions import IsSchoolAdmin, IsSchoolMember


def weekdays(start: date, end: date):
    current = start
    while current <= end:
        if current.weekday() < 5:
            yield current
        current += timedelta(days=1)


def closed_dates(start: date, end: date) -> dict[date, CalendarEvent]:
    """Weekdays in [start, end] the school is shut, mapped to the reason."""
    out = {}
    events = CalendarEvent.objects.filter(
        kind__in=CalendarEvent.CLOSED_KINDS, start_date__lte=end, end_date__gte=start,
    ).order_by('start_date')
    for event in events:
        for day in weekdays(max(event.start_date, start), min(event.end_date, end)):
            out.setdefault(day, event)
    return out


def closing_event_on(day: date) -> CalendarEvent | None:
    return (
        CalendarEvent.objects.filter(
            kind__in=CalendarEvent.CLOSED_KINDS, start_date__lte=day, end_date__gte=day,
        )
        .order_by('start_date')
        .first()
    )


def school_days_for_term(term: Term) -> dict:
    """
    ``{'effective', 'calculated', 'override', 'weekdays', 'closed_weekdays'}``.

    ``effective`` is what attendance and report cards show: the admin's
    override when set, otherwise the calculated count.
    """
    all_weekdays = sum(1 for _ in weekdays(term.start_date, term.end_date))
    closed = len(closed_dates(term.start_date, term.end_date))
    calculated = all_weekdays - closed
    override = term.total_school_days
    return {
        'effective': override if override else calculated,
        'calculated': calculated,
        'override': override,
        'weekdays': all_weekdays,
        'closed_weekdays': closed,
    }


# --- API ---------------------------------------------------------------------


class CalendarEventSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    closes_school = serializers.BooleanField(read_only=True)
    school_days_closed = serializers.SerializerMethodField()

    class Meta:
        model = CalendarEvent
        fields = (
            'id', 'title', 'kind', 'kind_label', 'start_date', 'end_date', 'notes',
            'closes_school', 'school_days_closed', 'created_at',
        )
        read_only_fields = ('id', 'created_at')
        # A one-day entry may leave the last day out.
        extra_kwargs = {'end_date': {'required': False}}

    def get_school_days_closed(self, obj):
        if not obj.closes_school:
            return 0
        return sum(1 for _ in weekdays(obj.start_date, obj.end_date))

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None) or start)
        if 'end_date' not in attrs and self.instance is None:
            attrs['end_date'] = end
        if start and end and end < start:
            raise serializers.ValidationError({'end_date': 'The last day must be on or after the first day.'})
        if start and end and (end - start).days > 120:
            raise serializers.ValidationError({'end_date': 'An entry can cover at most 120 days.'})
        return attrs


def _window_from_params(params):
    """(start, end) from ?term= or ?from=&to=; None when absent; raises on bad input."""
    term_id = (params.get('term') or '').strip()
    if term_id:
        term = Term.objects.filter(pk=term_id).first() if _is_uuid(term_id) else None
        if term is None:
            raise serializers.ValidationError({'term': 'Term not found.'})
        return term.start_date, term.end_date
    raw_from, raw_to = params.get('from'), params.get('to')
    if not raw_from and not raw_to:
        return None
    start = parse_date(raw_from or '') if raw_from else date.min
    end = parse_date(raw_to or '') if raw_to else date.max
    if start is None or end is None:
        raise serializers.ValidationError({'from': 'Use dates like 2026-12-01.'})
    return start, end


def _is_uuid(value):
    import uuid

    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True


def _log(action, request, event, **extra):
    ActivityLog.objects.create(
        action=action,
        actor=request.user,
        details={
            'title': event.title,
            'kind': event.get_kind_display(),
            'start_date': event.start_date.isoformat(),
            'end_date': event.end_date.isoformat(),
            **extra,
        },
    )


class CalendarEventViewSet(viewsets.ModelViewSet):
    serializer_class = CalendarEventSerializer
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']
    pagination_class = None

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [IsSchoolMember()]
        return [IsSchoolAdmin()]

    def get_queryset(self):
        qs = CalendarEvent.objects.all()
        if self.action == 'list':
            window = _window_from_params(self.request.query_params)
            if window:
                start, end = window
                qs = qs.filter(start_date__lte=end, end_date__gte=start)
        return qs

    def perform_create(self, serializer):
        event = serializer.save(created_by=self.request.user)
        _log(ActivityLog.Action.CALENDAR_ADDED, self.request, event)

    def perform_update(self, serializer):
        old = (serializer.instance.start_date, serializer.instance.end_date)
        event = serializer.save()
        # Only record the old dates when they moved; a renamed entry needs no "before".
        extra = {} if old == (event.start_date, event.end_date) else {
            'before': f'{old[0].isoformat()} to {old[1].isoformat()}',
        }
        _log(ActivityLog.Action.CALENDAR_CHANGED, self.request, event, **extra)

    def perform_destroy(self, instance):
        _log(ActivityLog.Action.CALENDAR_REMOVED, self.request, instance)
        instance.delete()


class TermCalendarView(APIView):
    """Everything the calendar page needs for one term (current term by default)."""

    permission_classes = [IsSchoolMember]

    def get(self, request):
        term_id = (request.query_params.get('term') or '').strip()
        if term_id:
            term = (
                Term.objects.select_related('session').filter(pk=term_id).first()
                if _is_uuid(term_id) else None
            )
        else:
            term = Term.objects.select_related('session').filter(is_active=True).first()
        if term is None:
            return Response(
                {'detail': 'Term not found.' if term_id else 'There is no current term.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        events = CalendarEvent.objects.filter(
            start_date__lte=term.end_date, end_date__gte=term.start_date,
        )
        closed = closed_dates(term.start_date, term.end_date)
        return Response({
            'term': {
                'id': str(term.pk),
                'label': str(term),
                'start_date': term.start_date,
                'end_date': term.end_date,
                'is_active': term.is_active,
            },
            'school_days': school_days_for_term(term),
            'events': CalendarEventSerializer(events, many=True).data,
            'closed_dates': sorted(d.isoformat() for d in closed),
        })
