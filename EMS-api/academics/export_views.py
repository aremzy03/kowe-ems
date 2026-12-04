"""CSV export of the student list (admin only)."""

from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Prefetch, Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.exports import csv_export, export_filename
from academics.models import (
    Arm,
    ClassLevel,
    DataExportLog,
    Enrollment,
    Student,
    StudentGuardianLink,
    Term,
)
from memberships.permissions import IsSchoolAdmin


def _get_or_none(model, raw, **extra):
    raw = (raw or '').strip()
    if not raw:
        return None, False
    try:
        return model.objects.get(pk=raw, **extra), False
    except (model.DoesNotExist, ValueError, DjangoValidationError):
        return None, True


def _guardian_name(guardian):
    if guardian.full_name:
        return guardian.full_name
    return guardian.user.get_full_name() if guardian.user_id else ''


STUDENT_HEADER = [
    'Admission number', 'Surname', 'First name', 'Gender', 'Date of birth',
    'Admission date', 'Term', 'Class', 'Arm', 'Placement',
    'Guardians', 'Relationship', 'Guardian phones', 'Guardian emails',
]


class StudentExportView(APIView):
    """
    GET /api/academics/exports/students/?term=&class_level=&arm=&search=

    Every student with their class for the term (the current term when
    none is given) and guardian contacts. ``class_level`` / ``arm`` keep only
    students placed there; ``search`` matches name or admission number like
    the Students page.
    """

    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        params = request.query_params
        term, bad_term = _get_or_none(Term, params.get('term'))
        if bad_term:
            return Response({'detail': 'Term not found.'}, status=status.HTTP_400_BAD_REQUEST)
        if term is None:
            term = Term.objects.filter(is_active=True).first()
        class_level, bad_class = _get_or_none(ClassLevel, params.get('class_level'))
        arm, bad_arm = _get_or_none(Arm, params.get('arm'))
        if bad_class or bad_arm:
            return Response({'detail': 'Class or arm not found.'}, status=status.HTTP_400_BAD_REQUEST)
        if (class_level or arm) and term is None:
            return Response(
                {'detail': 'Choose a term to filter by class.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        placements = Enrollment.objects.none()
        if term is not None:
            placements = (
                Enrollment.objects.filter(term=term)
                .select_related('class_level', 'arm')
                .order_by('status')  # 'active' sorts before withdrawn/graduated
            )
        students = Student.objects.prefetch_related(
            Prefetch('enrollments', queryset=placements, to_attr='term_placements'),
            Prefetch(
                'guardian_links',
                queryset=StudentGuardianLink.objects.select_related('guardian__user')
                .order_by('-is_primary_contact'),
                to_attr='links',
            ),
        ).order_by('last_name', 'first_name')

        search = (params.get('search') or '').strip()
        if search:
            students = students.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(admission_number__icontains=search)
            )
        if class_level or arm:
            placed = Enrollment.objects.filter(term=term, status=Enrollment.Status.ACTIVE)
            if class_level:
                placed = placed.filter(class_level=class_level)
            if arm:
                placed = placed.filter(arm=arm)
            students = students.filter(pk__in=placed.values('student_id'))

        rows = []
        for s in students:
            placement = s.term_placements[0] if s.term_placements else None
            guardians = [link.guardian for link in s.links]
            rows.append([
                s.admission_number,
                s.last_name,
                s.first_name,
                s.get_gender_display(),
                s.date_of_birth,
                s.admission_date,
                str(term) if term else '',
                placement.class_level.name if placement else '',
                placement.arm.name if placement else '',
                placement.get_status_display() if placement else 'Not placed',
                '; '.join(filter(None, (_guardian_name(g) for g in guardians))),
                '; '.join(g.get_relationship_to_student_display() for g in guardians),
                '; '.join(filter(None, (g.phone_number for g in guardians))),
                '; '.join(g.user.email for g in guardians if g.user_id),
            ])

        return csv_export(
            request=request,
            kind=DataExportLog.Kind.STUDENTS,
            filename=export_filename(
                'students',
                class_level.name if class_level else '',
                arm.name if arm else '',
            ),
            header=STUDENT_HEADER,
            rows=rows,
            filters={
                'term': str(term.pk) if term else None,
                'class_level': str(class_level.pk) if class_level else None,
                'arm': str(arm.pk) if arm else None,
                'search': search,
            },
        )
