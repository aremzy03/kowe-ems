"""
Announcements to parents.

Admin:
  GET  /api/communications/announcements/        sent announcements + delivery stats
  POST /api/communications/announcements/        send one (``dry_run`` previews who gets it)
  GET  /api/communications/announcements/<id>/   one announcement with stats and failures

Parent:
  GET  /api/communications/my-announcements/     announcements for their children's classes

The audience is resolved against active placements in the announcement's
term. Recipients are guardians with an account linked to a student in the
audience, counted once each however many children they have there.
"""

from __future__ import annotations

from collections import defaultdict

from django.db import transaction
from django.db.models import Count, Q
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import Arm, ClassLevel, Enrollment, StudentGuardianLink, Term
from academics.parent_access import linked_student_ids_for_parent
from communications.exceptions import PermanentNotificationError
from communications.models import Announcement, NotificationLog
from memberships.permissions import IsParent, IsSchoolAdmin

_EMAIL = NotificationLog.Channel.EMAIL
_WHATSAPP = NotificationLog.Channel.WHATSAPP
_CHANNELS = {
    Announcement.Channels.PORTAL: (),
    Announcement.Channels.EMAIL: (_EMAIL,),
    Announcement.Channels.WHATSAPP: (_WHATSAPP,),
    Announcement.Channels.BOTH: (_EMAIL, _WHATSAPP),
}


def audience_enrollments(*, term, audience, class_level=None, arm=None):
    qs = Enrollment.objects.filter(term=term, status=Enrollment.Status.ACTIVE)
    if audience == Announcement.Audience.ARM:
        qs = qs.filter(arm=arm)
    elif audience == Announcement.Audience.CLASS_LEVEL:
        qs = qs.filter(class_level=class_level)
    return qs


def plan_recipients(enrollments, channels):
    """
    Who receives an announcement, and who is left out.

    Returns ``{'users': [...], 'students', 'guardians', 'by_channel',
    'messages', 'skipped'}``. ``users`` is de-duplicated; ``by_channel``
    counts messages that will be queued per channel.
    """
    from communications.whatsapp_service import guardian_phone_e164

    student_ids = set(enrollments.values_list('student_id', flat=True))
    links = (
        StudentGuardianLink.objects.filter(student_id__in=student_ids)
        .select_related('guardian__user')
    )
    students_with_guardian = set()
    users = {}
    no_account = set()
    for link in links:
        students_with_guardian.add(link.student_id)
        user = link.guardian.user
        if user is None:
            no_account.add(link.guardian_id)
        elif user.is_active:
            users[user.pk] = user

    by_channel = {}
    no_phone = 0
    whatsapp_users = set()
    for channel in _CHANNELS[channels]:
        if channel == _EMAIL:
            by_channel[_EMAIL] = len(users)
        else:
            for user in users.values():
                try:
                    guardian_phone_e164(user)
                except PermanentNotificationError:
                    no_phone += 1
                else:
                    whatsapp_users.add(user.pk)
            by_channel[_WHATSAPP] = len(whatsapp_users)

    return {
        'users': list(users.values()),
        'whatsapp_user_ids': whatsapp_users,
        'students': len(student_ids),
        'guardians': len(users),
        'by_channel': by_channel,
        'messages': sum(by_channel.values()),
        'skipped': {
            'no_guardian': len(student_ids - students_with_guardian),
            'no_account': len(no_account),
            'no_phone': no_phone,
        },
    }


def _public_plan(plan):
    return {k: v for k, v in plan.items() if k not in ('users', 'whatsapp_user_ids')}


def delivery_stats(announcement_ids):
    """{announcement_id: {channel: {queued, sent, failed}}} from NotificationLog."""
    stats = defaultdict(lambda: defaultdict(lambda: {'queued': 0, 'sent': 0, 'failed': 0}))
    rows = (
        NotificationLog.objects.filter(
            trigger_type=NotificationLog.TriggerType.ANNOUNCEMENT,
            related_object_id__in=announcement_ids,
        )
        .values('related_object_id', 'channel', 'status')
        .annotate(n=Count('id'))
    )
    for row in rows:
        stats[row['related_object_id']][row['channel']][row['status']] = row['n']
    return {k: {ch: dict(v) for ch, v in by_ch.items()} for k, by_ch in stats.items()}


def _announcement_payload(a, stats=None, *, for_parent=False):
    data = {
        'id': str(a.id),
        'title': a.title,
        'body': a.body,
        'audience': a.audience,
        'audience_label': a.audience_label,
        'term': {'id': str(a.term_id), 'label': str(a.term)},
        'sent_at': a.sent_at,
    }
    if for_parent:
        return data
    sender = a.sent_by
    return {
        **data,
        'class_level': str(a.class_level_id) if a.class_level_id else None,
        'arm': str(a.arm_id) if a.arm_id else None,
        'channels': a.channels,
        'sent_by_name': sender.get_full_name() if sender else None,
        'recipient_count': a.recipient_count,
        'delivery': (stats or {}).get(a.id, {}),
    }


class AnnouncementSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120, trim_whitespace=True)
    body = serializers.CharField(max_length=2000, trim_whitespace=True)
    audience = serializers.ChoiceField(choices=Announcement.Audience.choices)
    term = serializers.PrimaryKeyRelatedField(queryset=Term.objects.all(), required=False)
    class_level = serializers.PrimaryKeyRelatedField(
        queryset=ClassLevel.objects.all(), required=False, allow_null=True,
    )
    arm = serializers.PrimaryKeyRelatedField(
        queryset=Arm.objects.select_related('class_level'), required=False, allow_null=True,
    )
    channels = serializers.ChoiceField(choices=Announcement.Channels.choices)
    dry_run = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if not attrs.get('term'):
            term = Term.objects.filter(is_active=True).first()
            if term is None:
                raise serializers.ValidationError(
                    {'term': 'Choose a term. There is no current term set for the school.'}
                )
            attrs['term'] = term
        audience = attrs['audience']
        if audience == Announcement.Audience.ARM:
            if not attrs.get('arm'):
                raise serializers.ValidationError({'arm': 'Choose the arm.'})
            attrs['class_level'] = attrs['arm'].class_level
        elif audience == Announcement.Audience.CLASS_LEVEL:
            if not attrs.get('class_level'):
                raise serializers.ValidationError({'class_level': 'Choose the class.'})
            attrs['arm'] = None
        else:
            attrs['class_level'] = None
            attrs['arm'] = None
        return attrs


class AnnouncementListView(APIView):
    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        from config.pagination import StandardPagination

        qs = Announcement.objects.select_related(
            'term__session', 'class_level', 'arm__class_level', 'sent_by',
        ).order_by('-sent_at', '-id')
        paginator = StandardPagination()
        items = list(paginator.paginate_queryset(qs, request, view=self))
        stats = delivery_stats([a.id for a in items])
        return paginator.get_paginated_response(
            [_announcement_payload(a, stats) for a in items]
        )

    def post(self, request):
        ser = AnnouncementSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        enrollments = audience_enrollments(
            term=data['term'], audience=data['audience'],
            class_level=data['class_level'], arm=data['arm'],
        )
        plan = plan_recipients(enrollments, data['channels'])
        if data['dry_run']:
            return Response({'dry_run': True, **_public_plan(plan)})
        if plan['students'] == 0:
            return Response(
                {'detail': 'No students are placed in this audience for the term.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from communications.email_service import EmailNotificationService
        from communications.whatsapp_service import WhatsAppNotificationService

        with transaction.atomic():
            announcement = Announcement.objects.create(
                title=data['title'],
                body=data['body'],
                audience=data['audience'],
                term=data['term'],
                class_level=data['class_level'],
                arm=data['arm'],
                channels=data['channels'],
                sent_by=request.user,
                recipient_count=plan['guardians'],
            )
            channels = _CHANNELS[data['channels']]

            def queue():
                email = EmailNotificationService()
                whatsapp = WhatsAppNotificationService()
                for user in plan['users']:
                    if _EMAIL in channels:
                        email.send_announcement(announcement, user)
                    if _WHATSAPP in channels and user.pk in plan['whatsapp_user_ids']:
                        whatsapp.send_announcement(announcement, user)

            # Queue after commit so a worker never looks for an unsaved row.
            transaction.on_commit(queue)
        return Response(
            {
                'dry_run': False,
                'announcement': _announcement_payload(announcement),
                **_public_plan(plan),
            },
            status=status.HTTP_201_CREATED,
        )


class AnnouncementDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    def get(self, request, pk):
        announcement = (
            Announcement.objects.select_related(
                'term__session', 'class_level', 'arm__class_level', 'sent_by',
            )
            .filter(pk=pk)
            .first()
        )
        if announcement is None:
            return Response({'detail': 'Announcement not found.'}, status=status.HTTP_404_NOT_FOUND)
        failed = (
            NotificationLog.objects.filter(
                trigger_type=NotificationLog.TriggerType.ANNOUNCEMENT,
                related_object_id=announcement.pk,
                status=NotificationLog.Status.FAILED,
            )
            .select_related('recipient')
            .order_by('recipient__email')
        )
        return Response({
            **_announcement_payload(announcement, delivery_stats([announcement.pk])),
            'failures': [
                {
                    'recipient_name': log.recipient.get_full_name(),
                    'recipient_email': log.recipient.email,
                    'channel': log.channel,
                    'error': log.error_message or '',
                }
                for log in failed
            ],
        })


def announcements_for_parent(user):
    """Announcements whose audience includes one of the parent's children."""
    student_ids = linked_student_ids_for_parent(user)
    if not student_ids:
        return Announcement.objects.none()
    placements = Enrollment.objects.filter(
        student_id__in=student_ids, status=Enrollment.Status.ACTIVE,
    ).values_list('term_id', 'class_level_id', 'arm_id')
    match = Q(pk__in=[])
    for term_id, class_level_id, arm_id in set(placements):
        match |= Q(term_id=term_id) & (
            Q(audience=Announcement.Audience.SCHOOL)
            | Q(audience=Announcement.Audience.CLASS_LEVEL, class_level_id=class_level_id)
            | Q(audience=Announcement.Audience.ARM, arm_id=arm_id)
        )
    return Announcement.objects.filter(match).select_related(
        'term__session', 'class_level', 'arm__class_level',
    )


class MyAnnouncementsView(APIView):
    permission_classes = [IsParent]

    def get(self, request):
        items = announcements_for_parent(request.user)[:50]
        return Response({
            'results': [_announcement_payload(a, for_parent=True) for a in items],
        })
