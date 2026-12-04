"""
Parent invite API (admin only), under ``/api/communications/parent-invites/``.

GET  summary/          who has a parent signed up, invited, failed, no contact
POST preview/          what Send would do: messages, invalid contacts, no contact
POST send/             queue the messages (skips parents messaged in the last
                       24 hours unless ``resend`` is true)
GET  ""                sent invites, one row per message (batch), newest first
POST <batch>/resend/   re-queue a failed message
GET  slips.pdf         printable code slips, 8 per A4 page

See EMS-Onboarding-Playbook.md, Prompt 5, and communications.parent_invites.
"""

from __future__ import annotations

import uuid

from django.db.models import Min
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from communications import parent_invites as invites
from communications.models import ParentInvite
from memberships.permissions import IsSchoolAdmin

PAGE_SIZE = 25


def _no_term():
    return Response(
        {'detail': 'Set the current term first. Invites go to parents of students in a class this term.'},
        status=status.HTTP_400_BAD_REQUEST,
    )


class _SendSerializer(serializers.Serializer):
    class_arm_ids = serializers.ListField(child=serializers.UUIDField(), required=False, allow_empty=True)
    channels = serializers.ListField(
        child=serializers.ChoiceField(choices=invites.SEND_CHANNELS),
        required=False,
        allow_empty=False,
        default=list(invites.SEND_CHANNELS),
    )
    resend = serializers.BooleanField(required=False, default=False)


def _plan(request):
    data = _SendSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    values = data.validated_data
    return invites.plan_invites(
        class_arm_ids=values.get('class_arm_ids') or None,
        channels=tuple(values['channels']),
        skip_recent=not values['resend'],
    )


class ParentInviteSummaryView(APIView):
    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        term = invites._current_term()
        totals = {key: 0 for key in invites.STATUSES}
        classes = {}
        if term is not None:
            for _sid, (arm_id, label, state) in invites.invite_statuses(term).items():
                totals[state] += 1
                row = classes.setdefault(arm_id, {
                    'arm_id': str(arm_id), 'class_name': label, 'students': 0,
                    **{key: 0 for key in invites.STATUSES},
                })
                row['students'] += 1
                row[state] += 1
        return Response({
            'term': {'id': str(term.pk), 'name': str(term)} if term else None,
            'totals': {'students': sum(totals.values()), **totals},
            'classes': sorted(classes.values(), key=lambda r: r['class_name']),
        })


class ParentInvitePreviewView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request):
        plan = _plan(request)
        if plan['term'] is None:
            return _no_term()
        return Response(plan)


class ParentInviteSendView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request):
        plan = _plan(request)
        if plan['term'] is None:
            return _no_term()
        if not plan['groups']:
            detail = 'There is no one to message.'
            if plan['recently_invited']:
                detail = (
                    'Everyone with a contact was messaged in the last 24 hours. '
                    'Choose to send again if you really mean to.'
                )
            return Response({'detail': detail, **plan}, status=status.HTTP_400_BAD_REQUEST)
        batches = invites.queue_invites(plan['groups'], sent_by=request.user)
        return Response({**plan, 'batches': batches}, status=status.HTTP_201_CREATED)


def _worst(statuses):
    for state in (ParentInvite.Status.FAILED, ParentInvite.Status.QUEUED, ParentInvite.Status.SENT):
        if state in statuses:
            return state
    return ParentInvite.Status.CANCELLED


class ParentInviteListView(APIView):
    """One entry per message (batch), newest first, 25 a page."""

    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        params = request.query_params
        rows = ParentInvite.objects.all()
        if params.get('channel') in ParentInvite.Channel.values:
            rows = rows.filter(channel=params['channel'])
        if params.get('status') in ParentInvite.Status.values:
            rows = rows.filter(batch__in=ParentInvite.objects.filter(status=params['status']).values('batch'))
        if params.get('arm'):
            try:
                arm = uuid.UUID(params['arm'])
            except ValueError:
                return Response({'arm': 'Not a valid id.'}, status=status.HTTP_400_BAD_REQUEST)
            term = invites._current_term()
            rows = rows.filter(
                student__enrollments__arm_id=arm,
                student__enrollments__term=term,
            )
        batches = rows.values('batch').annotate(first=Min('created_at')).order_by('-first')
        count = batches.count()
        try:
            page = max(1, int(params.get('page', 1)))
        except ValueError:
            page = 1
        ids = [b['batch'] for b in batches[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]]
        detail = (
            ParentInvite.objects.filter(batch__in=ids)
            .select_related('student', 'sent_by')
            .order_by('student__last_name', 'student__first_name')
        )
        term = invites._current_term()
        labels = invites.class_labels(term, [r.student_id for r in detail]) if term else {}
        grouped = {}
        for row in detail:
            entry = grouped.setdefault(row.batch, {
                'batch': str(row.batch),
                'channel': row.channel,
                'to': row.to,
                'parent_name': row.parent_name,
                'created_at': row.created_at,
                'sent_at': row.sent_at,
                'sent_by': row.sent_by.email if row.sent_by else None,
                'error_message': None,
                'statuses': set(),
                'students': [],
            })
            entry['statuses'].add(row.status)
            entry['error_message'] = entry['error_message'] or row.error_message
            entry['sent_at'] = entry['sent_at'] or row.sent_at
            entry['students'].append({
                'id': str(row.student_id),
                'name': invites._student_name(row.student),
                'class_name': labels.get(row.student_id, ''),
                'status': row.status,
            })
        results = []
        for batch_id in ids:
            entry = grouped.get(batch_id)
            if entry is None:
                continue
            entry['status'] = _worst(entry.pop('statuses'))
            results.append(entry)
        return Response({'count': count, 'page': page, 'page_size': PAGE_SIZE, 'results': results})


class ParentInviteResendView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request, batch):
        if not ParentInvite.objects.filter(batch=batch).exists():
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        if not invites.requeue_batch(batch):
            return Response(
                {'detail': 'Only a message that failed can be sent again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({'batch': str(batch), 'status': ParentInvite.Status.QUEUED})


# --------------------------------------------------------------------------
# Code slips
# --------------------------------------------------------------------------

SLIPS_PER_PAGE = 8


def _qr(text):
    import segno

    return segno.make(text, error='m').svg_data_uri(scale=3, border=1, dark='#211F26')


def _flag(value):
    return str(value or '').lower() in ('1', 'true', 'yes')


class ParentInviteSlipsView(APIView):
    """
    GET slips.pdf?class_arm_ids=a,b&only_without_contact=true

    One slip per student in a class this term whose parent hasn't signed up.
    ``only_without_contact`` keeps students no message can reach (no
    contact, or a contact with a bad phone/email). Each slip is recorded as
    a printed ParentInvite.
    """

    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        from academics.models import Student, StudentLinkingCode
        from academics.school_profile import branding_context
        from communications.email_service import school_link_context

        term = invites._current_term()
        if term is None:
            return _no_term()
        arm_ids = []
        for raw in (request.query_params.get('class_arm_ids') or '').split(','):
            if raw.strip():
                try:
                    arm_ids.append(uuid.UUID(raw.strip()))
                except ValueError:
                    return Response({'class_arm_ids': 'Not a valid id.'}, status=status.HTTP_400_BAD_REQUEST)
        plan = invites.plan_invites(class_arm_ids=arm_ids or None)
        if _flag(request.query_params.get('only_without_contact')):
            wanted = plan['no_contact'] + plan['invalid']
        else:
            wanted = plan['no_contact'] + plan['invalid'] + [s for g in plan['groups'] for s in g['students']]
        if not wanted:
            return Response(
                {'detail': 'Every student here already has a parent signed up, so there are no slips to print.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        by_id = {s['id']: s for s in wanted}
        students = list(Student.objects.filter(pk__in=list(by_id)))
        codes = invites.prepare_codes(students)
        expiry = dict(
            StudentLinkingCode.objects.filter(student__in=students, is_used=False)
            .values_list('code', 'expires_at')
        )
        _name, origin = school_link_context()
        short_url = origin.split('://', 1)[-1] + invites.SIGNUP_PATH
        batch = uuid.uuid4()
        now = timezone.now()
        guardian_ids = {s['id']: s.get('guardian_id') for s in wanted}
        ParentInvite.objects.bulk_create([
            ParentInvite(
                batch=batch,
                student=student,
                guardian_id=guardian_ids.get(str(student.pk)),
                channel=ParentInvite.Channel.PRINT,
                status=ParentInvite.Status.SENT,
                sent_by=request.user,
                sent_at=now,
            )
            for student in students
        ])
        slips = sorted(
            (
                {
                    'name': by_id[str(s.pk)]['name'],
                    'last_name': s.last_name,
                    'class_name': by_id[str(s.pk)]['class_name'],
                    'code': invites.format_code(codes[s.pk]),
                    'expires_at': expiry.get(codes[s.pk]),
                    'qr': _qr(invites.signup_url([codes[s.pk]])),
                }
                for s in students
            ),
            key=lambda x: (x['class_name'], x['last_name'], x['name']),
        )
        pages = [slips[i:i + SLIPS_PER_PAGE] for i in range(0, len(slips), SLIPS_PER_PAGE)]
        html = render_to_string(
            'communications/parent_invite_slips.html',
            {**branding_context(), 'pages': pages, 'signup_short_url': short_url},
        )
        from weasyprint import HTML

        response = HttpResponse(HTML(string=html, base_url=None).write_pdf(), content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="parent-code-slips.pdf"'
        response['Cache-Control'] = 'no-store'
        return response
