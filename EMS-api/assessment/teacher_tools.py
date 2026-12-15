"""
Teacher tools (item 11): progress on Home, whole-class remarks, and
"marks ready for review".

GET    /api/assessment/my-progress/?term=           — teacher
PATCH  /api/assessment/results/remarks/bulk/         — form teacher or admin
POST   /api/assessment/marks-ready/                  — assigned teacher or admin
DELETE /api/assessment/marks-ready/?subject=&class_level=&arm=&term=
"""

from __future__ import annotations

import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.class_teacher_assignments import class_teacher_assignments_for_teacher
from academics.models import Arm, ClassLevel, Enrollment, Student, Subject, Term
from academics.teacher_assignments import assignments_for_teacher
from assessment.models import AssessmentComponent, MarksReady, Score, TermResultSummary
from assessment.report_cards import assert_actor_may_edit_remarks, update_term_result_remarks
from memberships.models import SchoolMembership
from memberships.permissions import IsAdminOrTeacher, IsTeacher, resolve_request_membership


def _person(user):
    if user is None:
        return None
    return user.get_full_name() or user.email


def _first_message(exc):
    if hasattr(exc, 'message_dict'):
        for messages in exc.message_dict.values():
            if messages:
                return str(messages[0])
    messages = getattr(exc, 'messages', None) or [str(exc)]
    return str(messages[0])


def _drf_message(exc):
    detail = exc.detail
    while isinstance(detail, (list, dict)):
        if isinstance(detail, dict):
            detail = next(iter(detail.values()), '')
        else:
            detail = detail[0] if detail else ''
    return str(detail)


def _progress_term(user, raw_term):
    if raw_term:
        try:
            return Term.objects.select_related('session').get(pk=uuid.UUID(str(raw_term)))
        except (ValueError, TypeError, Term.DoesNotExist):
            raise ValidationError({'term': 'Choose a valid term.'})
    current = Term.objects.select_related('session').filter(is_active=True).first()
    if current is not None:
        return current
    latest = (
        assignments_for_teacher(user).order_by('-term__start_date').first()
        or class_teacher_assignments_for_teacher(user).order_by('-term__start_date').first()
    )
    return latest.term if latest is not None else None


def _active_student_ids(class_level_id, arm_id, term_id):
    return list(
        Enrollment.objects.filter(
            class_level_id=class_level_id,
            arm_id=arm_id,
            term_id=term_id,
            status=Enrollment.Status.ACTIVE,
        ).values_list('student_id', flat=True)
    )


def _published(student_ids, term_id):
    return TermResultSummary.objects.filter(
        student_id__in=student_ids, term_id=term_id, is_published=True,
    ).exists()


def _register_today(class_level_id, arm_id, term, student_count):
    """'taken', 'partial', 'not_taken', or 'no_school' for today."""
    from academics.calendar import closing_event_on
    from attendance.models import DailyAttendance

    today = timezone.localdate()
    if (
        today < term.start_date
        or today > term.end_date
        or today.weekday() >= 5
        or closing_event_on(today) is not None
    ):
        return 'no_school', 0
    marked = DailyAttendance.objects.filter(
        class_level_id=class_level_id, arm_id=arm_id, term_id=term.pk, date=today,
    ).count()
    if marked == 0:
        return 'not_taken', 0
    return ('taken' if marked >= student_count else 'partial'), marked


def subject_progress(*, subject_id, class_level_id, arm_id, term_id, student_ids=None):
    """Scores entered per component for one subject in one class arm."""
    if student_ids is None:
        student_ids = _active_student_ids(class_level_id, arm_id, term_id)
    components = list(
        AssessmentComponent.objects.filter(
            subject_id=subject_id, class_level_id=class_level_id, term_id=term_id,
        ).order_by('name')
    )
    scored = {}
    per_student = {}
    for student_id, component_id in Score.objects.filter(
        student_id__in=student_ids,
        assessment_component_id__in=[c.pk for c in components],
    ).values_list('student_id', 'assessment_component_id'):
        scored[component_id] = scored.get(component_id, 0) + 1
        per_student[student_id] = per_student.get(student_id, 0) + 1
    complete = sum(1 for count in per_student.values() if count >= len(components)) if components else 0
    return {
        'student_count': len(student_ids),
        'components': [
            {'id': str(c.pk), 'name': c.name, 'scored': scored.get(c.pk, 0)}
            for c in components
        ],
        'students_complete': complete,
        'is_complete': bool(components) and complete >= len(student_ids) and bool(student_ids),
    }


class MyProgressView(APIView):
    """What a teacher still has to do this term, for the Home page (item 11f)."""

    permission_classes = [IsTeacher]

    def get(self, request, *args, **kwargs):
        term = _progress_term(request.user, request.query_params.get('term'))
        if term is None:
            return Response({'term': None, 'term_name': None, 'assignments': [], 'form_classes': []})

        ready = {
            (r.subject_id, r.class_level_id, r.arm_id): r
            for r in MarksReady.objects.filter(term=term).select_related('marked_by')
        }
        assignments = []
        for a in (
            assignments_for_teacher(request.user)
            .filter(term=term)
            .select_related('subject', 'class_level', 'arm')
            .order_by('class_level__order', 'class_level__name', 'arm__name', 'subject__name')
        ):
            student_ids = _active_student_ids(a.class_level_id, a.arm_id, term.pk)
            progress = subject_progress(
                subject_id=a.subject_id,
                class_level_id=a.class_level_id,
                arm_id=a.arm_id,
                term_id=term.pk,
                student_ids=student_ids,
            )
            flag = ready.get((a.subject_id, a.class_level_id, a.arm_id))
            assignments.append({
                'assignment': str(a.pk),
                'subject': str(a.subject_id),
                'subject_name': a.subject.name,
                'class_level': str(a.class_level_id),
                'arm': str(a.arm_id),
                'class_name': f'{a.class_level.name} {a.arm.name}',
                **progress,
                'is_published': _published(student_ids, term.pk),
                'ready_at': flag.marked_at if flag else None,
                'ready_by_name': _person(flag.marked_by) if flag else None,
            })

        form_classes = []
        for ct in (
            class_teacher_assignments_for_teacher(request.user)
            .filter(term=term)
            .order_by('class_level__order', 'class_level__name', 'arm__name')
        ):
            student_ids = _active_student_ids(ct.class_level_id, ct.arm_id, term.pk)
            summaries = TermResultSummary.objects.filter(
                term=term, student_id__in=student_ids,
            )
            with_summary = summaries.count()
            with_remark = summaries.exclude(teacher_remark='').count()
            register, marked = _register_today(ct.class_level_id, ct.arm_id, term, len(student_ids))
            form_classes.append({
                'class_level': str(ct.class_level_id),
                'arm': str(ct.arm_id),
                'class_name': f'{ct.class_level.name} {ct.arm.name}',
                'student_count': len(student_ids),
                'register_today': register,
                'register_marked_today': marked,
                'results_calculated': with_summary,
                'remarks_written': with_remark,
                'remarks_to_write': max(len(student_ids) - with_remark, 0),
                'is_published': summaries.filter(is_published=True).exists(),
            })

        return Response({
            'term': str(term.pk),
            'term_name': f'{term.session.name} · {term.name}' if term.session_id else term.name,
            'today': timezone.localdate().isoformat(),
            'assignments': assignments,
            'form_classes': form_classes,
        })


class _RemarkRow(serializers.Serializer):
    student = serializers.UUIDField()
    teacher_remark = serializers.CharField(allow_blank=True, max_length=5000, trim_whitespace=True)


class BulkRemarksSerializer(serializers.Serializer):
    term = serializers.PrimaryKeyRelatedField(queryset=Term.objects.all())
    rows = _RemarkRow(many=True, allow_empty=False)

    def validate_rows(self, rows):
        if len(rows) > 200:
            raise serializers.ValidationError('Send at most 200 remarks at a time.')
        seen = set()
        for row in rows:
            if row['student'] in seen:
                raise serializers.ValidationError('Each student can appear only once.')
            seen.add(row['student'])
        return rows


class BulkRemarksView(APIView):
    """
    Save the class teacher's remark for many students at once (item 11g).

    Each row is checked and saved on its own, like the bulk score upsert:
    a row that fails (no results yet, published, not your class) does not
    stop the others. 200 when all saved, 207 when some, 400 when none.
    """

    permission_classes = [IsAdminOrTeacher]

    def patch(self, request, *args, **kwargs):
        serializer = BulkRemarksSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        term = serializer.validated_data['term']
        rows = serializer.validated_data['rows']
        students = Student.objects.in_bulk([r['student'] for r in rows])

        results = []
        for row in rows:
            student = students.get(row['student'])
            out = {'student': str(row['student'])}
            if student is None:
                results.append({**out, 'success': False, 'error': 'Student not found.'})
                continue
            try:
                with transaction.atomic():
                    assert_actor_may_edit_remarks(
                        request=request, student=student, term=term, fields={'teacher_remark'},
                    )
                    update_term_result_remarks(
                        student=student, term=term, teacher_remark=row['teacher_remark'],
                    )
            except DjangoValidationError as exc:
                results.append({**out, 'success': False, 'error': _first_message(exc)})
                continue
            except APIException as exc:
                results.append({**out, 'success': False, 'error': _drf_message(exc)})
                continue
            results.append({**out, 'success': True, 'teacher_remark': row['teacher_remark']})

        succeeded = sum(1 for r in results if r['success'])
        failed = len(results) - succeeded
        http_status = (
            status.HTTP_200_OK if failed == 0
            else status.HTTP_207_MULTI_STATUS if succeeded
            else status.HTTP_400_BAD_REQUEST
        )
        return Response(
            {'count': len(results), 'succeeded': succeeded, 'failed': failed, 'results': results},
            status=http_status,
        )


class MarksReadyScopeSerializer(serializers.Serializer):
    subject = serializers.PrimaryKeyRelatedField(queryset=Subject.objects.all())
    class_level = serializers.PrimaryKeyRelatedField(queryset=ClassLevel.objects.all())
    arm = serializers.PrimaryKeyRelatedField(queryset=Arm.objects.all())
    term = serializers.PrimaryKeyRelatedField(queryset=Term.objects.all())

    def validate(self, attrs):
        if attrs['arm'].class_level_id != attrs['class_level'].pk:
            raise serializers.ValidationError({'arm': 'That arm is not in this class.'})
        request = self.context['request']
        membership = resolve_request_membership(request)
        if membership is None:
            raise serializers.ValidationError('Active membership at this school is required.')
        if membership.role == SchoolMembership.Role.ADMIN:
            return attrs
        assigned = assignments_for_teacher(request.user).filter(
            subject=attrs['subject'],
            class_level=attrs['class_level'],
            arm=attrs['arm'],
            term=attrs['term'],
        ).exists()
        if not assigned:
            raise serializers.ValidationError('You don\'t teach this subject in this class.')
        return attrs


class MarksReadyView(APIView):
    """A teacher says a subject's marks are all in, or takes that back (item 11i)."""

    permission_classes = [IsAdminOrTeacher]

    def post(self, request, *args, **kwargs):
        serializer = MarksReadyScopeSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        scope = {k: serializer.validated_data[k] for k in ('subject', 'class_level', 'arm', 'term')}
        flag, created = MarksReady.objects.get_or_create(
            **scope, defaults={'marked_by': request.user},
        )
        if not created:
            flag.marked_by = request.user
            flag.marked_at = timezone.now()
            flag.save(update_fields=['marked_by', 'marked_at'])
        return Response(
            {
                'detail': 'Marked as ready for review.',
                'ready_at': flag.marked_at,
                'ready_by_name': _person(flag.marked_by),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def delete(self, request, *args, **kwargs):
        serializer = MarksReadyScopeSerializer(
            data=request.query_params, context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        scope = {k: serializer.validated_data[k] for k in ('subject', 'class_level', 'arm', 'term')}
        MarksReady.objects.filter(**scope).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def marks_ready_for_class(*, class_level, arm, term):
    """Per-subject readiness for the admin Results page."""
    from academics.models import ClassSubjectAssignment

    subjects = {}
    for component in AssessmentComponent.objects.filter(
        class_level=class_level, term=term,
    ).select_related('subject'):
        subjects.setdefault(component.subject_id, component.subject)
    flags = {
        f.subject_id: f
        for f in MarksReady.objects.filter(
            class_level=class_level, arm=arm, term=term,
        ).select_related('marked_by')
    }
    teachers = {}
    for csa in ClassSubjectAssignment.objects.filter(
        class_level=class_level, arm=arm, term=term,
    ).select_related('teacher'):
        teachers.setdefault(csa.subject_id, []).append(_person(csa.teacher))
    rows = []
    for subject_id, subject in sorted(subjects.items(), key=lambda kv: kv[1].name):
        flag = flags.get(subject_id)
        rows.append({
            'subject': str(subject_id),
            'subject_name': subject.name,
            'teachers': teachers.get(subject_id, []),
            'is_ready': flag is not None,
            'ready_at': flag.marked_at if flag else None,
            'ready_by_name': _person(flag.marked_by) if flag else None,
        })
    return rows
