"""Academics API: admin CRUD + linking-code redemption + parent placeholders."""

import uuid

from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.throttles import LinkingCodeIPThrottle, LinkingCodeUserThrottle
from academics.class_teacher_assignments import class_teacher_assignments_for_teacher
from academics.models import (
    Arm,
    ClassLevel,
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Enrollment,
    Guardian,
    Session,
    Student,
    StudentGuardianLink,
    Subject,
    Term,
)
from academics.parent_access import (
    HasLinkedStudentAccess,
    filter_queryset_for_parent_student_access,
    linked_student_ids_for_parent,
)
from academics.parent_status import PARENT_STATUSES, annotate_parent_status
from academics.serializers import (
    ArmSerializer,
    ClassLevelSerializer,
    ClassSubjectAssignmentSerializer,
    ClassTeacherAssignmentSerializer,
    EnrollmentSerializer,
    GuardianSerializer,
    LinkingCodeRedeemSerializer,
    SessionSerializer,
    StudentDetailSerializer,
    StudentGuardianLinkSerializer,
    StudentSerializer,
    SubjectSerializer,
    TermSerializer,
)
from academics.teacher_assignments import assignments_for_teacher
from config.search import student_search_q
from memberships.permissions import (
    IsAdminOrTeacher,
    IsAdminOrTeacherOrBursar,
    IsParent,
    IsSchoolAdmin,
    IsSchoolMember,
    IsTeacher,
)


# ---------------------------------------------------------------------------
# Admin-facing academic structure CRUD (Prompt 6)
# ---------------------------------------------------------------------------


class ProtectedDestroyMixin:
    """Map Django ProtectedError (PROTECT FKs) to 409 instead of a 500."""

    protected_delete_detail = (
        'This record is still referenced by other data and cannot be deleted.'
    )

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {'detail': self.protected_delete_detail},
                status=status.HTTP_409_CONFLICT,
            )


class SessionViewSet(ProtectedDestroyMixin, viewsets.ModelViewSet):
    """
    Sessions: any school member may list/retrieve (term pickers need labels).
    Writes stay admin-only.
    """

    queryset = Session.objects.all()
    serializer_class = SessionSerializer

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [IsSchoolMember()]
        return [IsSchoolAdmin()]


class TermViewSet(ProtectedDestroyMixin, viewsets.ModelViewSet):
    """
    Terms: any school member may list/retrieve (parent results and attendance
    need the term id). Writes stay admin-only.
    """

    queryset = Term.objects.select_related('session').all()
    serializer_class = TermSerializer

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [IsSchoolMember()]
        return [IsSchoolAdmin()]


class ClassLevelViewSet(ProtectedDestroyMixin, viewsets.ModelViewSet):
    """
    Class levels: teachers and bursars may list/retrieve (marks / invoicing);
    writes are admin-only.
    """

    queryset = ClassLevel.objects.all()
    serializer_class = ClassLevelSerializer

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [IsAdminOrTeacherOrBursar()]
        return [IsSchoolAdmin()]

    def _overview_scope(self, request, level=None):
        """``?term=`` (default: the current term) and ``?arm=``, an arm of ``level``."""
        raw_term = request.query_params.get('term')
        terms = Term.objects.select_related('session')
        if raw_term:
            term = terms.filter(pk=raw_term).first() if _is_uuid(raw_term) else None
        else:
            term = terms.filter(is_active=True).first()
        if term is None:
            raise serializers.ValidationError({'term': ['Choose a term.']})
        raw_arm = request.query_params.get('arm')
        if level is None or not raw_arm:
            return term, None
        arm = level.arms.filter(pk=raw_arm).first() if _is_uuid(raw_arm) else None
        if arm is None:
            raise serializers.ValidationError({'arm': [f'{level.name} has no such arm.']})
        return term, arm

    @action(detail=False, methods=['get'], url_path='overview')
    def overview_list(self, request):
        """GET /api/academics/class-levels/overview/?term= — one row per class."""
        from academics.class_overview import build_class_list

        term, _ = self._overview_scope(request)
        return Response(build_class_list(term))

    @action(detail=True, methods=['get'], url_path='overview')
    def overview(self, request, pk=None):
        """GET /api/academics/class-levels/{id}/overview/?term=&arm= — the class page."""
        from academics.class_overview import build_class_overview

        level = self.get_object()
        term, arm = self._overview_scope(request, level)
        return Response(build_class_overview(level, term, arm))

    @action(detail=True, methods=['get'], url_path='students')
    def students(self, request, pk=None):
        """GET /api/academics/class-levels/{id}/students/?term=&arm=&search= — paged."""
        from academics.class_overview import class_enrollments, student_rows

        level = self.get_object()
        term, arm = self._overview_scope(request, level)
        rows = class_enrollments(term, class_level=level).select_related('student', 'arm')
        if arm is not None:
            rows = rows.filter(arm=arm)
        search = (request.query_params.get('search') or '').strip()
        if search:
            rows = rows.filter(student_search_q(search, prefix='student__'))
        page = self.paginate_queryset(rows.order_by('student__last_name', 'student__first_name', 'id'))
        return self.get_paginated_response(student_rows(page, term))

    @action(detail=False, methods=['post'], url_path='preset')
    def preset(self, request):
        """
        POST /api/academics/class-levels/preset/ {groups: [nursery|primary|jss|ss], arms: [A] | [A, B]}

        Adds the standard classes that are missing (D11). Safe to run twice.
        """
        from academics.class_preset import PRESET_ARMS, PRESET_GROUPS, apply_preset

        groups = request.data.get('groups')
        arms = request.data.get('arms', ['A'])
        errors = {}
        if not isinstance(groups, list) or not groups or any(g not in PRESET_GROUPS for g in groups):
            errors['groups'] = f'Choose one or more of: {", ".join(PRESET_GROUPS)}.'
        if not isinstance(arms, list) or not arms or any(a not in PRESET_ARMS for a in arms):
            errors['arms'] = 'Choose arm A, or arms A and B.'
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        result = apply_preset(groups, [a for a in PRESET_ARMS if a in arms])
        created = bool(result['created_levels'] or result['created_arms'])
        return Response(result, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=False, methods=['post'], url_path='set-subjects')
    def set_subjects(self, request):
        """
        POST /api/academics/class-levels/set-subjects/ {class_levels: [id], subjects: [id]}

        Gives each class the same subject list, replacing what it had.
        """
        level_ids = request.data.get('class_levels')
        subject_ids = request.data.get('subjects')
        errors = {}
        if not isinstance(level_ids, list) or not level_ids or not all(_is_uuid(i) for i in level_ids):
            errors['class_levels'] = 'Choose at least one class.'
        if not isinstance(subject_ids, list) or not all(_is_uuid(i) for i in subject_ids):
            errors['subjects'] = 'Send the subjects as a list.'
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        levels = list(ClassLevel.objects.filter(pk__in=level_ids))
        subjects = list(Subject.objects.filter(pk__in=subject_ids))
        if len(levels) != len(set(level_ids)) or len(subjects) != len(set(subject_ids)):
            return Response(
                {'detail': 'A class or subject no longer exists. Refresh and try again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            for level in levels:
                level.subjects.set(subjects)
        levels.sort(key=lambda level: (level.order, level.name))
        return Response(ClassLevelSerializer(levels, many=True).data)

    @action(detail=False, methods=['post'], url_path='reorder')
    def reorder(self, request):
        """
        POST /api/academics/class-levels/reorder/ {ids: [every class level id, in order]}

        Sets the order classes are listed in and move up through at rollover.
        """
        from academics.class_order import reorder

        ids = request.data.get('ids')
        if not isinstance(ids, list):
            return Response({'ids': 'Send every class id, in order.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            levels = reorder(ids)
        except ValueError as exc:
            return Response({'ids': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ClassLevelSerializer(levels, many=True).data)


class ArmViewSet(ProtectedDestroyMixin, viewsets.ModelViewSet):
    """
    Arms: teachers and bursars may list/retrieve; writes are admin-only.
    """

    queryset = Arm.objects.select_related('class_level').all()
    serializer_class = ArmSerializer

    @action(detail=False, methods=['post'], url_path='bulk')
    def bulk(self, request):
        """
        POST /api/academics/arms/bulk/ {class_levels: [id], name: "C"}

        Gives each class an arm with this name, skipping classes that have it.
        """
        from academics.bulk_setup import add_arm_to_levels

        name = str(request.data.get('name') or '').strip()
        ids = request.data.get('class_levels')
        errors = {}
        if not name or len(name) > 20:
            errors['name'] = 'Type the arm name, for example C.'
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and _is_uuid(i) for i in ids):
            errors['class_levels'] = 'Choose at least one class.'
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        if ClassLevel.objects.filter(pk__in=ids).count() != len(set(ids)):
            return Response(
                {'class_levels': 'One of those classes no longer exists. Refresh and try again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        result = add_arm_to_levels(ids, name)
        return Response(result, status=status.HTTP_201_CREATED if result['created'] else status.HTTP_200_OK)

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [IsAdminOrTeacherOrBursar()]
        return [IsSchoolAdmin()]


class SubjectViewSet(ProtectedDestroyMixin, viewsets.ModelViewSet):
    """
    Subjects: teachers and bursars may list/retrieve; writes are admin-only.
    """

    queryset = Subject.objects.all()
    serializer_class = SubjectSerializer

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [IsAdminOrTeacherOrBursar()]
        return [IsSchoolAdmin()]

    @action(detail=False, methods=['post'], url_path='bulk')
    def bulk(self, request):
        """
        POST /api/academics/subjects/bulk/ {subjects: [{code, name}]}

        Adds the subjects that are missing: standard subjects or a pasted list.
        Safe to run twice; a code already used by another subject is reported.
        """
        from academics.bulk_setup import MAX_ROWS, add_subjects

        rows = request.data.get('subjects')
        if not isinstance(rows, list) or not rows:
            return Response({'subjects': 'Send at least one subject.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(rows) > MAX_ROWS:
            return Response({'subjects': f'Send at most {MAX_ROWS} subjects at a time.'}, status=status.HTTP_400_BAD_REQUEST)
        problems = []
        for index, row in enumerate(rows, start=1):
            code = str((row or {}).get('code') or '').strip() if isinstance(row, dict) else ''
            name = str((row or {}).get('name') or '').strip() if isinstance(row, dict) else ''
            if not code or not name:
                problems.append(f'Row {index} needs a code and a name.')
            elif len(code) > 20 or len(name) > 100:
                problems.append(f'Row {index}: codes are at most 20 characters and names 100.')
        if problems:
            return Response({'subjects': ' '.join(problems[:5])}, status=status.HTTP_400_BAD_REQUEST)
        result = add_subjects(rows)
        return Response(result, status=status.HTTP_201_CREATED if result['created'] else status.HTTP_200_OK)


def _is_uuid(value):
    import uuid

    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True


class StudentViewSet(ProtectedDestroyMixin, viewsets.ModelViewSet):
    """
    Student CRUD — school admin only.

    Create uses ``create_with_linking_code`` (via StudentSerializer) and
    returns the generated unused linking code in the response body.

    ``POST …/students/{id}/regenerate-linking-code/`` invalidates unused
    codes for that student (``is_used=True``, ``used_by`` left null so it
    is distinguishable from a parent redeem) and issues a new unused code
    via ``Student.generate_unused_linking_code``.
    """

    queryset = Student.objects.prefetch_related('linking_codes').all()
    serializer_class = StudentSerializer
    permission_classes = [IsSchoolAdmin]

    def destroy(self, request, *args, **kwargs):
        """Delete the student. Payment records keep their name (academics/removal.py)."""
        from academics.removal import remove_student

        return Response(remove_student(self.get_object(), actor=request.user))

    def get_serializer_class(self):
        if self.action in ('retrieve', 'create', 'regenerate_linking_code'):
            return StudentDetailSerializer
        return StudentSerializer

    def get_queryset(self):
        qs = Student.objects.prefetch_related('linking_codes')
        if self.action in ('retrieve', 'create', 'regenerate_linking_code'):
            qs = qs.prefetch_related('guardian_links__guardian__user')
        if self.action == 'list':
            qs = self._filter_list(qs)
        return qs

    def _filter_list(self, qs):
        """
        ``?search=`` name or admission number; ``?class_level=&arm=`` placed
        there in the current term; ``?placement=unplaced`` not in any class
        this term; ``?parent=linked|pending|none`` by parent-link status.
        Every row carries its current-term class, arm and parent status.
        """
        from django.db.models import Exists, OuterRef, Subquery

        params = self.request.query_params
        term = Term.objects.filter(is_active=True).first()
        placements = Enrollment.objects.filter(
            student=OuterRef('pk'), term=term,
        ).order_by('status')  # active before withdrawn / graduated
        qs = qs.annotate(
            class_level_name=Subquery(placements.values('class_level__name')[:1]),
            arm_name=Subquery(placements.values('arm__name')[:1]),
        ).order_by('last_name', 'first_name')
        qs = annotate_parent_status(qs)

        search = (params.get('search') or '').strip()
        if search:
            qs = qs.filter(student_search_q(search))
        class_level = (params.get('class_level') or '').strip()
        arm = (params.get('arm') or '').strip()
        if class_level or arm:
            here = Enrollment.objects.filter(student=OuterRef('pk'), term=term)
            if class_level:
                here = here.filter(class_level_id=class_level if _is_uuid(class_level) else None)
            if arm:
                here = here.filter(arm_id=arm if _is_uuid(arm) else None)
            qs = qs.filter(Exists(here))
        if params.get('placement') == 'unplaced':
            qs = qs.exclude(Exists(Enrollment.objects.filter(student=OuterRef('pk'), term=term)))
        parent = (params.get('parent') or '').strip()
        if parent in PARENT_STATUSES:
            qs = qs.filter(parent_status=parent)
        return qs

    @action(detail=True, methods=['get'], url_path='profile')
    def profile(self, request, pk=None):
        """GET /api/academics/students/{id}/profile/ — one-page student record."""
        from academics.student_profile import build_student_profile

        return Response(build_student_profile(self.get_object()))

    @action(detail=True, methods=['post'], url_path='regenerate-linking-code')
    def regenerate_linking_code(self, request, pk=None):
        student = self.get_object()
        with transaction.atomic():
            locked = Student.objects.select_for_update().get(pk=student.pk)
            locked.linking_codes.filter(is_used=False).update(
                is_used=True,
                used_at=timezone.now(),
            )
            locked.generate_unused_linking_code()
        refreshed = self.get_queryset().get(pk=student.pk)
        serializer = self.get_serializer(refreshed)
        return Response(serializer.data)


def _uuid_query_param(value):
    """Return a UUID string, or None if missing/blank. False if invalid."""
    if value is None or str(value).strip() == '':
        return None
    try:
        return str(uuid.UUID(str(value).strip()))
    except (ValueError, TypeError, AttributeError):
        return False


class GuardianViewSet(viewsets.ModelViewSet):
    """
    Guardian contact CRUD — school admin only.

    Destroy is refused with 409 while any ``StudentGuardianLink`` exists.
    The model FK is ``CASCADE``, so unlinking first is required to avoid
    silently dropping parent↔student relationships. Unlinked rows may be
    deleted; the parent ``User`` (if any) is left in the public schema.
    """

    queryset = Guardian.objects.select_related('user').all()
    serializer_class = GuardianSerializer
    permission_classes = [IsSchoolAdmin]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.student_links.exists():
            return Response(
                {
                    'detail': (
                        'This guardian is still linked to one or more students. '
                        'Unlink them first, then delete.'
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        return super().destroy(request, *args, **kwargs)


class StudentGuardianLinkViewSet(viewsets.ModelViewSet):
    """
    Link / unlink guardians and students — school admin only.

    List accepts ``?student=<uuid>`` and ``?guardian=<uuid>``. PATCH may
    set ``is_primary_contact``; promoting one link demotes the others for
    that student.
    """

    queryset = StudentGuardianLink.objects.select_related(
        'student',
        'guardian',
        'guardian__user',
    ).all()
    serializer_class = StudentGuardianLinkSerializer
    permission_classes = [IsSchoolAdmin]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        qs = StudentGuardianLink.objects.select_related(
            'student',
            'guardian',
            'guardian__user',
        )
        student_id = _uuid_query_param(self.request.query_params.get('student'))
        if student_id is False:
            return qs.none()
        if student_id:
            qs = qs.filter(student_id=student_id)

        guardian_id = _uuid_query_param(self.request.query_params.get('guardian'))
        if guardian_id is False:
            return qs.none()
        if guardian_id:
            qs = qs.filter(guardian_id=guardian_id)
        return qs


class EnrollmentViewSet(ProtectedDestroyMixin, viewsets.ModelViewSet):
    """Enrollment CRUD — school admin only. Blocks duplicate active placements."""

    queryset = Enrollment.objects.select_related(
        'student',
        'class_level',
        'arm',
        'session',
        'term',
    ).all()
    serializer_class = EnrollmentSerializer
    permission_classes = [IsSchoolAdmin]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == 'list':
            qs = self._filter_list(qs)
        return qs

    def _filter_list(self, qs):
        """
        ``?term=&class_level=&arm=`` (uuids), ``?status=`` (a status choice),
        ``?search=`` student name or admission number. A malformed value is a
        400, never a silently empty page.
        """
        params = self.request.query_params
        errors = {}
        for field in ('term', 'class_level', 'arm'):
            value = _uuid_query_param(params.get(field))
            if value is False:
                errors[field] = ['Must be a valid id.']
            elif value:
                qs = qs.filter(**{f'{field}_id': value})
        status_value = (params.get('status') or '').strip()
        if status_value:
            if status_value not in Enrollment.Status.values:
                errors['status'] = [
                    f'Must be one of: {", ".join(Enrollment.Status.values)}.'
                ]
            else:
                qs = qs.filter(status=status_value)
        if errors:
            raise serializers.ValidationError(errors)
        search = (params.get('search') or '').strip()
        if search:
            qs = qs.filter(student_search_q(search, prefix='student__'))
        return qs.order_by('student__last_name', 'student__first_name', 'id')


class ClassSubjectAssignmentViewSet(viewsets.ModelViewSet):
    """
    Admin CRUD for which teacher teaches which subject to which class/arm/term.

    Teachers use ``MyClassSubjectAssignmentsView`` (read-only, own rows only).
    """

    queryset = ClassSubjectAssignment.objects.select_related(
        'teacher',
        'subject',
        'class_level',
        'arm',
        'term',
        'term__session',
    ).all()
    serializer_class = ClassSubjectAssignmentSerializer
    permission_classes = [IsSchoolAdmin]

    def get_queryset(self):
        return _for_term(super().get_queryset(), self.request)

    @action(detail=False, methods=['post'], url_path='bulk')
    def bulk(self, request):
        """
        POST /api/academics/class-subject-assignments/bulk/
        {teacher, subject, term, arms: [id], replace: false}

        One teacher takes one subject in many classes. A class someone else
        already teaches it in is reported, or handed over when ``replace``.
        """
        from academics.assignment_bulk import assign_subject_to_arms

        arm_ids = request.data.get('arms')
        if not isinstance(arm_ids, list) or not arm_ids or not all(_is_uuid(i) for i in arm_ids):
            return Response({'arms': 'Choose at least one class.'}, status=status.HTTP_400_BAD_REQUEST)
        if Arm.objects.filter(pk__in=arm_ids).count() != len(set(arm_ids)):
            return Response({'arms': 'One of those classes no longer exists. Refresh and try again.'},
                            status=status.HTTP_400_BAD_REQUEST)
        fields = ClassSubjectAssignmentSerializer().fields
        values, errors = {}, {}
        for key in ('teacher', 'subject', 'term'):
            try:
                values[key] = fields[key].run_validation(request.data.get(key))
            except serializers.ValidationError as exc:
                errors[key] = exc.detail
        if 'teacher' in values:
            try:
                ClassSubjectAssignmentSerializer().validate_teacher(values['teacher'])
            except serializers.ValidationError as exc:
                errors['teacher'] = exc.detail
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        result = assign_subject_to_arms(
            teacher=values['teacher'], subject=values['subject'], term=values['term'],
            arm_ids=arm_ids, replace=bool(request.data.get('replace')),
        )
        changed = result['created'] or result['replaced']
        return Response(result, status=status.HTTP_201_CREATED if changed else status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='classes-in-use')
    def classes_in_use(self, request):
        """
        GET /api/academics/class-subject-assignments/classes-in-use/?term=<id>

        Arm ids with active students this term: the classes the setup
        checklist and to-dos count, so the assignments page counts the same.
        """
        from academics.todos import _enrolled_arms

        term = Term.objects.filter(pk=request.query_params.get('term')).first() \
            if _is_uuid(request.query_params.get('term')) else None
        if term is None:
            return Response({'term': 'Choose a term.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response({'arms': [str(arm_id) for _, arm_id in _enrolled_arms(term)]})

    @action(detail=False, methods=['post'], url_path='copy')
    def copy(self, request):
        """
        POST /api/academics/class-subject-assignments/copy/
        {from_term, to_term, subject_teachers: true, form_teachers: true}

        Carries over another term's teachers where ``to_term`` has none yet.
        """
        from academics.assignment_bulk import copy_term_assignments

        terms = {
            str(t.pk): t for t in Term.objects.filter(
                pk__in=[i for i in (request.data.get('from_term'), request.data.get('to_term')) if _is_uuid(i)],
            )
        }
        source = terms.get(str(request.data.get('from_term')))
        target = terms.get(str(request.data.get('to_term')))
        if source is None or target is None or source.pk == target.pk:
            return Response({'detail': 'Choose two different terms.'}, status=status.HTTP_400_BAD_REQUEST)
        result = copy_term_assignments(
            source=source, target=target,
            subject_teachers=request.data.get('subject_teachers', True) is not False,
            form_teachers=request.data.get('form_teachers', True) is not False,
        )
        changed = result['subject_teachers'] or result['form_teachers']
        return Response(result, status=status.HTTP_201_CREATED if changed else status.HTTP_200_OK)


def _for_term(queryset, request):
    """``?term=<id>`` limits a list to one term; without it every term is listed."""
    term = request.query_params.get('term')
    if term and _is_uuid(term):
        return queryset.filter(term_id=term)
    return queryset


class ClassTeacherAssignmentViewSet(viewsets.ModelViewSet):
    """
    Admin CRUD for which teacher is form/class teacher for a class/arm/term.

    Teachers use ``MyClassTeacherAssignmentsView`` (read-only, own rows only).
    Independent of subject-teacher assignments.
    """

    queryset = ClassTeacherAssignment.objects.select_related(
        'teacher',
        'class_level',
        'arm',
        'term',
        'term__session',
    ).all()
    serializer_class = ClassTeacherAssignmentSerializer
    permission_classes = [IsSchoolAdmin]

    def get_queryset(self):
        return _for_term(super().get_queryset(), self.request)


# ---------------------------------------------------------------------------
# Teacher-scoped assignment lists (Phase 2 Prompt 1 / Phase 3 Prompt 1)
# ---------------------------------------------------------------------------


class MyClassSubjectAssignmentsView(APIView):
    """
    GET /api/academics/my-assignments/

    Read-only list of ClassSubjectAssignment rows for the authenticated
    teacher. Foundation for scoping later teacher-facing assessment endpoints.
    """

    permission_classes = [IsTeacher]

    def get(self, request, *args, **kwargs):
        qs = assignments_for_teacher(request.user).order_by(
            'term__start_date',
            'class_level__name',
            'arm__name',
            'subject__name',
        )
        data = ClassSubjectAssignmentSerializer(qs, many=True).data
        return Response({'count': len(data), 'results': data})


class MyClassTeacherAssignmentsView(APIView):
    """
    GET /api/academics/my-classes/

    Read-only list of ClassTeacherAssignment rows for the authenticated
    teacher — the class/arm/term combos where they are the form teacher.
    Distinct from ``my-assignments/`` (subject teaching).
    """

    permission_classes = [IsTeacher]

    def get(self, request, *args, **kwargs):
        qs = class_teacher_assignments_for_teacher(request.user).order_by(
            'term__start_date',
            'class_level__name',
            'arm__name',
        )
        data = ClassTeacherAssignmentSerializer(qs, many=True).data
        return Response({'count': len(data), 'results': data})


# ---------------------------------------------------------------------------
# Parent linking + placeholders (Prompt 4) — unchanged behaviour
# ---------------------------------------------------------------------------


class LinkingCodeRedeemView(APIView):
    """
    POST /api/academics/linking-codes/redeem/

    Authenticated parent submits a school-issued code. Marks it used and
    creates/attaches Guardian + StudentGuardianLink for the bound student.

    Throttled per parent and per IP so codes cannot be guessed (audit M-8).
    """

    permission_classes = [IsParent]
    throttle_classes = [LinkingCodeUserThrottle, LinkingCodeIPThrottle]

    def post(self, request, *args, **kwargs):
        serializer = LinkingCodeRedeemSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        linking_code = serializer.save()
        return Response(
            {
                'detail': 'Linking code redeemed.',
                'code': linking_code.code,
                'student_id': (
                    str(linking_code.student_id) if linking_code.student_id else None
                ),
                'student_name': (
                    f'{linking_code.student.first_name} {linking_code.student.last_name}'.strip()
                    if linking_code.student_id else ''
                ),
                'linked_student_count': len(linked_student_ids_for_parent(request.user)),
            },
            status=status.HTTP_200_OK,
        )


class MyStudentsPlaceholderView(APIView):
    """
    GET /api/academics/my-students/

    Placeholder student-data shaped endpoint for parents. Returns only
    students with a StudentGuardianLink. Before any redemption, the list is
    empty — no leakage of which students exist.
    """

    permission_classes = [IsParent]

    def get(self, request, *args, **kwargs):
        qs = filter_queryset_for_parent_student_access(
            Student.objects.all(),
            request.user,
        ).order_by('last_name', 'first_name')
        # Class and terms per child (items 12a, 12f): the current term's
        # class when enrolled, else the latest; terms newest first.
        enrollments = {}
        for e in (
            Enrollment.objects.filter(student__in=qs)
            .exclude(status=Enrollment.Status.WITHDRAWN)
            .select_related('class_level', 'arm', 'term', 'term__session')
            .order_by('-term__start_date')
        ):
            enrollments.setdefault(e.student_id, []).append(e)

        def placement(student_id):
            rows = enrollments.get(student_id, [])
            current = next((e for e in rows if e.term.is_active), None) or (rows[0] if rows else None)
            return current, rows

        from academics.models import ClassTeacherAssignment

        form_teachers = {}
        for cta in ClassTeacherAssignment.objects.filter(
            term__is_active=True,
        ).select_related('teacher'):
            form_teachers[(cta.class_level_id, cta.arm_id, cta.term_id)] = (
                cta.teacher.get_full_name() or ''
            )

        students = []
        for s in qs:
            current, rows = placement(s.pk)
            students.append({
                'id': str(s.id),
                'first_name': s.first_name,
                'last_name': s.last_name,
                'admission_number': s.admission_number,
                'current_class': (
                    f'{current.class_level.name} {current.arm.name}'.strip() if current else None
                ),
                'current_term': str(current.term_id) if current else None,
                'form_teacher': (
                    form_teachers.get((current.class_level_id, current.arm_id, current.term_id)) or None
                    if current else None
                ),
                'enrolled_terms': [
                    {
                        'id': str(e.term_id),
                        'name': e.term.name,
                        'session_name': e.term.session.name if e.term.session_id else '',
                        'class_name': f'{e.class_level.name} {e.arm.name}'.strip(),
                        'is_active': e.term.is_active,
                    }
                    for e in rows
                ],
            })
        return Response({'count': len(students), 'results': students})


class ParentStudentAccessExampleView(APIView):
    """
    GET /api/academics/my-students/<uuid:student_id>/

    Demonstrates HasLinkedStudentAccess object-level gating. Unlinked student
    IDs return 403 — no PII leak for students the parent is not linked to.

    Path moved under ``my-students/`` so admin StudentViewSet can own
    ``/api/academics/students/``.
    """

    permission_classes = [HasLinkedStudentAccess]

    def get(self, request, student_id, *args, **kwargs):
        try:
            student = Student.objects.get(pk=student_id)
        except Student.DoesNotExist:
            # Same denial as unlinked — do not reveal whether the UUID exists.
            self.permission_denied(request, message=HasLinkedStudentAccess.message)
            return  # pragma: no cover

        self.check_object_permissions(request, student)
        return Response(
            {
                'id': str(student.id),
                'first_name': student.first_name,
                'last_name': student.last_name,
                'admission_number': student.admission_number,
            }
        )


# ---------------------------------------------------------------------------
# Term rollover and promotion
# ---------------------------------------------------------------------------


class _ClassMapEntrySerializer(serializers.Serializer):
    # ``from`` is a Python keyword, so it is renamed on the way in.
    to = serializers.UUIDField(allow_null=True, required=False)
    arm_map = serializers.DictField(child=serializers.UUIDField(), required=False)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        source = data.get('from') if isinstance(data, dict) else None
        if not source:
            raise serializers.ValidationError({'from': 'Required.'})
        value['from'] = str(source)
        return value


class RolloverSerializer(serializers.Serializer):
    source_term = serializers.PrimaryKeyRelatedField(queryset=Term.objects.select_related('session'))
    target_term = serializers.PrimaryKeyRelatedField(queryset=Term.objects.select_related('session'))
    class_map = _ClassMapEntrySerializer(many=True, required=False)
    student_actions = serializers.DictField(
        child=serializers.ChoiceField(choices=['promote', 'repeat', 'withdraw', 'graduate']),
        required=False,
    )
    copy_subject_assignments = serializers.BooleanField(default=True)
    copy_form_teachers = serializers.BooleanField(default=True)
    copy_assessment_schemes = serializers.BooleanField(default=True)
    copy_timetable = serializers.BooleanField(default=True)
    make_target_current = serializers.BooleanField(default=False)
    dry_run = serializers.BooleanField(default=True)


class RolloverView(APIView):
    """
    POST /api/academics/rollover/ — school admin.

    ``dry_run`` (default true) returns the plan without writing. Send the
    same body with ``dry_run: false`` to apply it in one transaction.
    See academics/rollover.py for the rules.
    """

    permission_classes = [IsSchoolAdmin]

    def post(self, request):
        from django.core.exceptions import ValidationError as DjangoValidationError

        from academics.rollover import plan_rollover

        serializer = RolloverSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = plan_rollover(
                source_term=data['source_term'],
                target_term=data['target_term'],
                class_map=data.get('class_map'),
                student_actions=data.get('student_actions'),
                copy_subject_assignments=data['copy_subject_assignments'],
                copy_form_teachers=data['copy_form_teachers'],
                copy_assessment_schemes=data['copy_assessment_schemes'],
                copy_timetable=data['copy_timetable'],
                make_target_current=data['make_target_current'],
                dry_run=data['dry_run'],
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': exc.messages}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        if result.get('applied'):
            from academics.models import ActivityLog

            ActivityLog.objects.create(
                action=ActivityLog.Action.PROMOTION_RUN
                if result['mode'] == 'promotion' else ActivityLog.Action.ROLLOVER_RUN,
                actor=request.user,
                details={
                    'source_term': result['source_term'],
                    'target_term': result['target_term'],
                    'totals': result['totals'],
                    'copies': result['copies'],
                    'make_target_current': result['make_target_current'],
                },
            )
        return Response(result, status=status.HTTP_200_OK)


class StudentImportView(APIView):
    """
    POST /api/academics/students/import/ (multipart) — school admin.

    Fields: ``file`` (CSV or .xlsx), optional ``term`` (enrol rows that name a
    class), ``dry_run`` (default true), ``skip_invalid`` (default false),
    ``create_missing`` (default false: create classes/arms the file names).
    GET returns the CSV template. Rules in academics/student_import.py.
    """

    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        from django.http import HttpResponse

        from academics.student_import import template_csv

        response = HttpResponse(template_csv(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="kowe-students-template.csv"'
        return response

    def post(self, request):
        from django.core.exceptions import ValidationError as DjangoValidationError

        from academics.student_import import import_students

        upload = request.FILES.get('file')
        if upload is None:
            return Response({'file': ['Choose a CSV or Excel (.xlsx) file.']}, status=status.HTTP_400_BAD_REQUEST)
        term = None
        term_id = (request.data.get('term') or '').strip()
        if term_id:
            try:
                term = Term.objects.select_related('session').get(pk=term_id)
            except (Term.DoesNotExist, ValueError, DjangoValidationError):
                return Response({'term': ['Unknown term.']}, status=status.HTTP_400_BAD_REQUEST)

        def flag(name, default):
            raw = str(request.data.get(name, '')).strip().lower()
            return default if raw == '' else raw in ('1', 'true', 'yes', 'on')

        try:
            result = import_students(
                data=upload.read(),
                term=term,
                dry_run=flag('dry_run', True),
                skip_invalid=flag('skip_invalid', False),
                create_missing=flag('create_missing', False),
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': exc.messages}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        if result.get('applied'):
            from academics.models import ActivityLog

            ActivityLog.objects.create(
                action=ActivityLog.Action.STUDENTS_IMPORTED,
                actor=request.user,
                details={
                    'file_name': getattr(upload, 'name', ''),
                    'created': len(result['created']),
                    'skipped_rows': result['totals']['errors'],
                    'term': result['term'],
                    'created_classes': result['created_classes'],
                    'created_arms': len(result['created_arms']),
                },
            )
        return Response(result)
