"""
Let a school delete attendance, remarks and parent contacts when it chooses.

POST /api/academics/records-deletion/
     {what, term? | student?, dry_run (default true)}

``what``
  attendance  register marks and their change history
  remarks     teacher and head remarks, and notes on register marks
  contacts    parents and guardians

Scope: one ``student``, or in bulk a finished ``term`` for attendance and
remarks, and for contacts every student who has left (withdrawn or graduated,
and in no class this term). ``dry_run`` only counts.

Stored report cards that print the deleted details are deleted too; the next
download makes a new one without them. School admin only, and logged.
"""

from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import (
    ActivityLog,
    Enrollment,
    Guardian,
    Student,
    StudentGuardianLink,
    Term,
)
from documents.models import StoredDocument
from documents.services import delete_documents
from memberships.permissions import IsSchoolAdmin

LABELS = {'attendance': 'Attendance', 'remarks': 'Remarks', 'contacts': 'Parent contacts'}


class RecordsDeletionSerializer(serializers.Serializer):
    what = serializers.ChoiceField(choices=list(LABELS))
    term = serializers.PrimaryKeyRelatedField(
        queryset=Term.objects.select_related('session'), required=False, allow_null=True,
    )
    student = serializers.PrimaryKeyRelatedField(
        queryset=Student.objects.all(), required=False, allow_null=True,
    )
    dry_run = serializers.BooleanField(default=True)

    def validate(self, attrs):
        term, student = attrs.get('term'), attrs.get('student')
        if attrs['what'] == 'contacts':
            if term:
                raise serializers.ValidationError({'term': 'Parent contacts don’t belong to a term.'})
        elif bool(term) == bool(student):
            raise serializers.ValidationError({'term': 'Choose a term or a student.'})
        if term and term.is_active:
            raise serializers.ValidationError(
                {'term': 'This is the current term. Choose one that has finished.'}
            )
        return attrs


def students_who_left():
    current = Term.objects.filter(is_active=True).first()
    here = Enrollment.objects.filter(
        student=OuterRef('pk'), term=current, status=Enrollment.Status.ACTIVE,
    )
    # The latest placement decides, so someone who came back hasn't left.
    latest = Enrollment.objects.filter(student=OuterRef('pk')).order_by(
        '-term__start_date', '-enrolled_at',
    )
    return Student.objects.annotate(last_status=Subquery(latest.values('status')[:1])).filter(
        ~Exists(here), last_status__in=[Enrollment.Status.WITHDRAWN, Enrollment.Status.GRADUATED],
    )


def _delete_report_cards(scope):
    delete_documents(StoredDocument.objects.filter(kind=StoredDocument.Kind.REPORT_CARD, **scope))


def _attendance(scope, dry_run):
    from attendance.models import AttendanceAuditLog, DailyAttendance

    marks = DailyAttendance.objects.filter(**scope)
    count = marks.count()
    if not dry_run:
        # The history has no term, so match it by the marks being deleted.
        same_mark = marks.filter(student=OuterRef('student'), date=OuterRef('date'))
        history = (
            AttendanceAuditLog.objects.filter(student=scope['student'])
            if 'student' in scope
            else AttendanceAuditLog.objects.filter(Exists(same_mark))
        )
        history.delete()
        marks.delete()
        _delete_report_cards(scope)
    return {'count': count}


def _remarks(scope, dry_run):
    from assessment.models import TermResultSummary
    from attendance.models import DailyAttendance

    summaries = TermResultSummary.objects.filter(**scope).exclude(teacher_remark='', admin_remark='')
    notes = DailyAttendance.objects.filter(**scope).exclude(remarks='')
    count = summaries.count() + notes.count()
    if not dry_run:
        summaries.update(teacher_remark='', admin_remark='')
        notes.update(remarks='')
        _delete_report_cards(scope)
    return {'count': count}


def _contacts(students, dry_run):
    from memberships.models import SchoolMembership

    links = StudentGuardianLink.objects.filter(student__in=students)
    other_child = StudentGuardianLink.objects.filter(guardian=OuterRef('pk')).exclude(
        student__in=students,
    )
    guardian_ids = list(
        Guardian.objects.filter(Exists(links.filter(guardian=OuterRef('pk'))), ~Exists(other_child))
        .values_list('pk', flat=True)
    )
    guardians = Guardian.objects.filter(pk__in=guardian_ids)
    user_ids = list(guardians.filter(user__isnull=False).values_list('user_id', flat=True))
    # Contacts shared with a child who is still here are only unlinked.
    counts = {'count': len(guardian_ids), 'with_account': len(user_ids)}
    if not dry_run:
        links.delete()
        guardians.delete()
        # With no child here they are no longer a member of this school. An
        # account in no school at all is erased after six months.
        SchoolMembership.objects.filter(
            user_id__in=user_ids, role=SchoolMembership.Role.PARENT,
        ).delete()
    return counts


class RecordsDeletionView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request):
        serializer = RecordsDeletionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        what, dry_run = data['what'], data['dry_run']
        term, student = data.get('term'), data.get('student')
        with transaction.atomic():
            if what == 'contacts':
                students = Student.objects.filter(pk=student.pk) if student else students_who_left()
                # Fixed before anything is deleted.
                students = list(students.values_list('pk', flat=True))
                counts = _contacts(students, dry_run)
            else:
                scope = {'student': student} if student else {'term': term}
                counts = (_attendance if what == 'attendance' else _remarks)(scope, dry_run)
            if not dry_run:
                if student:
                    where = f'student {student.admission_number}'
                elif term:
                    where = f'{term.session.name} {term.name} term'
                else:
                    where = 'students who have left'
                ActivityLog.objects.create(
                    action=ActivityLog.Action.RECORDS_DELETED,
                    actor=request.user,
                    details={'what': LABELS[what], 'scope': where, 'count': counts['count']},
                )
        return Response({'what': what, 'dry_run': dry_run, **counts})
