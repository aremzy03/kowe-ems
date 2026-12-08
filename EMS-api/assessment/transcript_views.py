"""
Transcript endpoints (item 13).

Parents (linked children only)
  GET  /api/assessment/transcripts/requests/            their requests
  POST /api/assessment/transcripts/requests/            {student, purpose, recipient?}
  GET  /api/assessment/transcripts/issued/<id>/pdf/     an issued transcript of a linked child

Admins
  GET  /api/assessment/transcripts/requests/            all requests, waiting first, with fees owed
  POST /api/assessment/transcripts/requests/<id>/issue/
  POST /api/assessment/transcripts/requests/<id>/decline/   {reason}
  POST /api/assessment/transcripts/issue/               {student}  (no parent request)
  GET  /api/assessment/transcripts/preview/<student>/   PDF marked "preview, not valid"
  GET  /api/assessment/transcripts/issued/              ?student=
  GET  /api/assessment/transcripts/issued/<id>/pdf/
  POST /api/assessment/transcripts/issued/<id>/revoke/  {reason}

Anyone (no login; school from X-Tenant-Slug)
  GET  /api/assessment/transcripts/verify/<code>/       valid / revoked / not found, never scores

Bursars and teachers get 403 everywhere.
"""

from __future__ import annotations

import uuid

from django.db.models import Case, IntegerField, Value, When
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import Student
from academics.parent_access import linked_student_ids_for_parent
from accounts.throttles import ReportCardThrottle, TranscriptVerifyThrottle
from assessment.models import IssuedTranscript, TermResultSummary, TranscriptRequest
from config.pagination import StandardPagination
from assessment.transcripts import (
    TranscriptError,
    build_transcript_data,
    decline_request,
    display_code,
    issue_transcript,
    issued_transcript_pdf_bytes,
    normalize_code,
    render_transcript_pdf,
    revoke_transcript,
    transcript_filename,
)
from documents.services import pdf_response
from memberships.models import SchoolMembership
from memberships.permissions import IsSchoolAdmin, IsSchoolMember, resolve_request_membership

NOT_ALLOWED = 'Only parents and school admins can use transcripts.'
NOT_FOUND = {'valid': False, 'status': 'not_found', 'detail': 'No transcript with that code.'}


def _person(user):
    if user is None:
        return ''
    return f'{user.first_name} {user.last_name}'.strip() or user.email


def _student_name(student):
    return f'{student.first_name} {student.last_name}'.strip()


def _role(request):
    membership = resolve_request_membership(request)
    return membership.role if membership else None


def _issued_payload(issued):
    if issued is None:
        return None
    return {
        'id': str(issued.pk),
        'code': display_code(issued.code),
        'sessions_covered': issued.sessions_covered,
        'issued_at': issued.issued_at,
        'issued_by': _person(issued.issued_by),
        'revoked_at': issued.revoked_at,
        'revoke_reason': issued.revoke_reason,
    }


def _request_payload(row, *, admin=False, owed=None, published=None):
    # Reverse one-to-one: getattr's default covers "no IssuedTranscript yet".
    issued = getattr(row, 'issued', None)
    data = {
        'id': str(row.pk),
        'student': str(row.student_id),
        'student_name': _student_name(row.student),
        'admission_number': row.student.admission_number,
        'purpose': row.purpose,
        'recipient': row.recipient,
        'status': row.status,
        'status_label': row.get_status_display(),
        'created_at': row.created_at,
        'decided_at': row.decided_at,
        'decline_reason': row.decline_reason,
        'issued': _issued_payload(issued),
    }
    if admin:
        data.update(
            {
                'requested_by': _person(row.requested_by),
                'decided_by': _person(row.decided_by),
                'owed': owed,
                'published_terms': published,
            }
        )
    return data


def _owed(student):
    from finance.reports import student_fee_history

    try:
        return student_fee_history(student)['outstanding']
    except Exception:
        return None


def _published_terms(student_ids):
    counts = {}
    for sid in TermResultSummary.objects.filter(
        student_id__in=student_ids, is_published=True,
    ).values_list('student_id', flat=True):
        counts[sid] = counts.get(sid, 0) + 1
    return counts


def _pdf(data, code, *, issued_at=None, revoked=False):
    pdf = render_transcript_pdf(data=data, code=code, issued_at=issued_at, revoked=revoked)
    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{transcript_filename(data, code)}"'
    response['Cache-Control'] = 'no-store'
    return response


class TranscriptRequestCreateSerializer(serializers.Serializer):
    student = serializers.UUIDField()
    purpose = serializers.CharField(max_length=200, trim_whitespace=True)
    recipient = serializers.CharField(max_length=200, required=False, allow_blank=True, trim_whitespace=True)


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300, trim_whitespace=True)


class TranscriptRequestListView(APIView):
    permission_classes = [IsSchoolMember]

    def get(self, request, *args, **kwargs):
        role = _role(request)
        qs = TranscriptRequest.objects.select_related(
            'student', 'requested_by', 'decided_by', 'issued', 'issued__issued_by',
        )
        if role == SchoolMembership.Role.PARENT:
            rows = qs.filter(
                requested_by=request.user,
                student_id__in=linked_student_ids_for_parent(request.user),
            ).order_by('-created_at', '-id')
            paginator = StandardPagination()
            page = paginator.paginate_queryset(rows, request, view=self)
            return paginator.get_paginated_response([_request_payload(r) for r in page])
        if role != SchoolMembership.Role.ADMIN:
            return Response({'detail': NOT_ALLOWED}, status=403)
        status = request.query_params.get('status')
        if status in TranscriptRequest.Status.values:
            qs = qs.filter(status=status)
        ordered = qs.annotate(
            waiting=Case(
                When(status=TranscriptRequest.Status.PENDING, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        ).order_by('waiting', '-created_at', '-id')
        paginator = StandardPagination()
        rows = list(paginator.paginate_queryset(ordered, request, view=self))
        published = _published_terms({r.student_id for r in rows})
        owed_cache = {}
        payload = []
        for r in rows:
            owed = None
            if r.status == TranscriptRequest.Status.PENDING:
                if r.student_id not in owed_cache:
                    owed_cache[r.student_id] = _owed(r.student)
                owed = owed_cache[r.student_id]
            payload.append(
                _request_payload(r, admin=True, owed=owed, published=published.get(r.student_id, 0))
            )
        return paginator.get_paginated_response(payload)

    def post(self, request, *args, **kwargs):
        if _role(request) != SchoolMembership.Role.PARENT:
            return Response(
                {'detail': 'Parents request transcripts. Admins issue them from the Transcripts page.'},
                status=403,
            )
        serializer = TranscriptRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student_id = serializer.validated_data['student']
        if student_id not in linked_student_ids_for_parent(request.user):
            return Response({'detail': 'You can only ask for a transcript for your own child.'}, status=403)
        student = Student.objects.get(pk=student_id)
        if TranscriptRequest.objects.filter(
            student=student, status=TranscriptRequest.Status.PENDING,
        ).exists():
            return Response(
                {'detail': f'A transcript request for {student.first_name} is already waiting for the school.'},
                status=400,
            )
        if not TermResultSummary.objects.filter(student=student, is_published=True).exists():
            return Response(
                {'detail': f'{student.first_name} has no published results yet, so there is nothing to put on a transcript.'},
                status=400,
            )
        row = TranscriptRequest.objects.create(
            student=student,
            requested_by=request.user,
            purpose=serializer.validated_data['purpose'],
            recipient=serializer.validated_data.get('recipient', ''),
        )
        return Response(_request_payload(row), status=201)


class TranscriptRequestIssueView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk, *args, **kwargs):
        row = get_object_or_404(TranscriptRequest.objects.select_related('student'), pk=pk)
        try:
            issued = issue_transcript(student=row.student, actor=request.user, request_obj=row)
        except TranscriptError as exc:
            return Response({'detail': str(exc)}, status=400)
        return Response(_issued_payload(issued), status=201)


class TranscriptRequestDeclineView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk, *args, **kwargs):
        row = get_object_or_404(TranscriptRequest.objects.select_related('student'), pk=pk)
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            row = decline_request(request_obj=row, actor=request.user, reason=serializer.validated_data['reason'])
        except TranscriptError as exc:
            return Response({'detail': str(exc)}, status=400)
        return Response({'id': str(row.pk), 'status': row.status})


class TranscriptIssueDirectView(APIView):
    """An admin issues a transcript with no parent request (walk-ins, former students)."""

    permission_classes = [IsSchoolAdmin]

    def post(self, request, *args, **kwargs):
        student_id = request.data.get('student')
        student = Student.objects.filter(pk=student_id).first() if student_id else None
        if student is None:
            return Response({'detail': 'Choose a student.'}, status=400)
        try:
            issued = issue_transcript(student=student, actor=request.user)
        except TranscriptError as exc:
            return Response({'detail': str(exc)}, status=400)
        return Response(_issued_payload(issued), status=201)


class TranscriptPreviewView(APIView):
    permission_classes = [IsSchoolAdmin]
    throttle_classes = [ReportCardThrottle]

    def get(self, request, student_id, *args, **kwargs):
        student = get_object_or_404(Student, pk=student_id)
        try:
            data = build_transcript_data(student)
        except TranscriptError as exc:
            return Response({'detail': str(exc)}, status=400)
        return _pdf(data, None)


class IssuedTranscriptListView(APIView):
    permission_classes = [IsSchoolAdmin]

    def get(self, request, *args, **kwargs):
        qs = IssuedTranscript.objects.select_related('student', 'issued_by', 'request')
        student = (request.query_params.get('student') or '').strip()
        if student:
            try:
                uuid.UUID(student)
            except ValueError:
                return Response({'student': ['Must be a valid id.']}, status=400)
            qs = qs.filter(student_id=student)
        paginator = StandardPagination()
        rows = []
        for t in paginator.paginate_queryset(qs.order_by('-issued_at', '-id'), request, view=self):
            row = _issued_payload(t)
            row.update(
                {
                    'student': str(t.student_id),
                    'student_name': _student_name(t.student),
                    'admission_number': t.student.admission_number,
                    'purpose': t.request.purpose if t.request else '',
                }
            )
            rows.append(row)
        return paginator.get_paginated_response(rows)


class IssuedTranscriptPDFView(APIView):
    permission_classes = [IsSchoolMember]
    throttle_classes = [ReportCardThrottle]

    def get(self, request, pk, *args, **kwargs):
        issued = get_object_or_404(IssuedTranscript.objects.select_related('student'), pk=pk)
        role = _role(request)
        if role == SchoolMembership.Role.PARENT:
            if issued.student_id not in linked_student_ids_for_parent(request.user):
                return Response({'detail': 'Not found.'}, status=404)
        elif role != SchoolMembership.Role.ADMIN:
            return Response({'detail': NOT_ALLOWED}, status=403)
        # Permission checks above run before any storage read.
        pdf = issued_transcript_pdf_bytes(issued, created_by=request.user)
        return pdf_response(pdf, transcript_filename(issued.data, issued.code), no_store=True)


class IssuedTranscriptRevokeView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk, *args, **kwargs):
        issued = get_object_or_404(IssuedTranscript.objects.select_related('student'), pk=pk)
        serializer = ReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            issued = revoke_transcript(issued=issued, actor=request.user, reason=serializer.validated_data['reason'])
        except TranscriptError as exc:
            return Response({'detail': str(exc)}, status=400)
        return Response(_issued_payload(issued))


class TranscriptVerifyView(APIView):
    """
    Public check of a printed transcript. Shows who it was issued to and
    when, never scores. Unknown and malformed codes get the same answer.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [TranscriptVerifyThrottle]

    def get(self, request, code, *args, **kwargs):
        from academics.school_profile import school_name

        issued = (
            IssuedTranscript.objects.select_related('student')
            .filter(code=normalize_code(code))
            .first()
        )
        if issued is None:
            return Response(NOT_FOUND, status=404)
        student = issued.student
        revoked = issued.revoked_at is not None
        return Response(
            {
                'valid': not revoked,
                'status': 'revoked' if revoked else 'valid',
                'code': display_code(issued.code),
                'school_name': school_name(),
                'student_name': issued.data.get('student', {}).get('name') or _student_name(student),
                'admission_number': student.admission_number,
                'sessions_covered': issued.sessions_covered,
                'issued_at': issued.issued_at,
                'revoked_at': issued.revoked_at,
            }
        )
