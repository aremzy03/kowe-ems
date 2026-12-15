"""
Form teacher's class list (item 11e).

GET /api/academics/my-class/?term=<uuid>

Students in the caller's ``ClassTeacherAssignment`` classes for one term,
with guardian names and phone numbers. Read-only and scoped to the form
teacher: no fees, no other classes. ``term`` defaults to the current term,
or to the latest term the teacher was form teacher in.
"""

from __future__ import annotations

import uuid

from django.db.models import Prefetch
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.class_teacher_assignments import class_teacher_assignments_for_teacher
from academics.models import Enrollment, StudentGuardianLink, Term
from memberships.permissions import IsTeacher


def _guardian_row(link):
    g = link.guardian
    name = g.full_name
    if not name and g.user_id:
        name = g.user.get_full_name() or g.user.email
    return {
        'name': name or 'Guardian',
        'relationship': g.get_relationship_to_student_display(),
        'phone_number': g.phone_number,
        'is_primary_contact': link.is_primary_contact,
    }


def resolve_form_term(user, raw_term):
    """The term to show: the one asked for, else current, else the latest assigned."""
    assignments = class_teacher_assignments_for_teacher(user)
    if raw_term:
        try:
            return Term.objects.select_related('session').get(pk=uuid.UUID(str(raw_term)))
        except (ValueError, TypeError, Term.DoesNotExist):
            raise ValidationError({'term': 'Choose a valid term.'})
    current = assignments.filter(term__is_active=True).first()
    if current is not None:
        return current.term
    latest = assignments.order_by('-term__start_date').first()
    return latest.term if latest is not None else None


class MyFormClassView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request, *args, **kwargs):
        term = resolve_form_term(request.user, request.query_params.get('term'))
        if term is None:
            return Response({'term': None, 'term_name': None, 'classes': []})

        assignments = (
            class_teacher_assignments_for_teacher(request.user)
            .filter(term=term)
            .order_by('class_level__order', 'class_level__name', 'arm__name')
        )
        links = Prefetch(
            'student__guardian_links',
            queryset=StudentGuardianLink.objects.select_related('guardian__user').order_by(
                '-is_primary_contact', 'guardian__full_name',
            ),
        )
        classes = []
        for a in assignments:
            enrollments = (
                Enrollment.objects.filter(
                    class_level_id=a.class_level_id,
                    arm_id=a.arm_id,
                    term_id=term.pk,
                    status=Enrollment.Status.ACTIVE,
                )
                .select_related('student')
                .prefetch_related(links)
                .order_by('student__last_name', 'student__first_name')
            )
            classes.append({
                'class_level': str(a.class_level_id),
                'arm': str(a.arm_id),
                'class_name': f'{a.class_level.name} {a.arm.name}',
                'students': [
                    {
                        'id': str(e.student_id),
                        'name': f'{e.student.last_name}, {e.student.first_name}',
                        'admission_number': e.student.admission_number,
                        'gender': e.student.get_gender_display(),
                        'guardians': [
                            _guardian_row(link) for link in e.student.guardian_links.all()
                        ],
                    }
                    for e in enrollments
                ],
            })
        return Response({
            'term': str(term.pk),
            'term_name': f'{term.session.name} · {term.name}' if term.session_id else term.name,
            'classes': classes,
        })
