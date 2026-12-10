"""Assessment API: CA components, scores, term results, broadsheet, report cards."""

import logging
import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from academics.models import Enrollment
from documents.models import StoredDocument
from documents.services import (
    current_document,
    pdf_response,
    store_report_card,
    stored_pdf_response,
)
from academics.teacher_assignments import (
    IsAssignedTeacherOrAdmin,
    assignments_for_teacher,
)
from assessment.models import (
    WEIGHT_TOTAL_REQUIRED,
    AssessmentComponent,
    AuditLog,
    Score,
    TermResult,
    TermResultSummary,
    scheme_weight_sum,
)
from assessment.report_cards import (
    REPORT_CARD_TEMPLATE_VERSION,
    render_report_card_pdf,
    report_card_filename,
)
from assessment.serializers import (
    AssessmentComponentSerializer,
    AuditLogSerializer,
    BroadsheetQuerySerializer,
    BulkScoreUpsertSerializer,
    CloneSchemeSerializer,
    PublishClassResultsSerializer,
    RecomputeClassResultsSerializer,
    ReportCardQuerySerializer,
    ScoreSerializer,
    SetSchemeSerializer,
    StudentTermResultsQuerySerializer,
    TermResultRemarksSerializer,
    RegenerateReportCardsSerializer,
    UnpublishClassResultsSerializer,
    TermResultSerializer,
    TermResultSummarySerializer,
)
from assessment.services import assignment_scope_for_score
from memberships.models import SchoolMembership
from accounts.throttles import ReportCardRegenerateThrottle, ReportCardThrottle
from memberships.permissions import (
    IsAdminOrTeacher,
    IsAdminOrTeacherOrParent,
    IsSchoolAdmin,
    IsTeacher,
    resolve_request_membership,
)

logger = logging.getLogger(__name__)

RESULTS_NOT_PUBLISHED_DETAIL = (
    'Results for this term have not been published yet.'
)


def _unpublished_parent_results_payload(student, term):
    """Parent read with no averages, positions, remarks, or subject scores."""
    return {
        'student': str(student.pk),
        'student_name': f'{student.last_name}, {student.first_name}',
        'term': str(term.pk),
        'term_name': term.name,
        'summary': None,
        'subject_results': [],
        'is_published': False,
        'detail': RESULTS_NOT_PUBLISHED_DETAIL,
    }


def _filter_uuid_params(queryset, params, mapping):
    """
    Apply ``?param=<uuid>`` filters. A malformed value matches nothing
    instead of raising a 500 from the ORM (audit L-1).
    """
    for param, field in mapping:
        raw = params.get(param)
        if not raw:
            continue
        try:
            value = uuid.UUID(str(raw).strip())
        except (ValueError, TypeError, AttributeError):
            return queryset.none()
        queryset = queryset.filter(**{field: value})
    return queryset


def filter_components_for_teacher(queryset, user):
    """
    Restrict AssessmentComponent rows to schemes the teacher is assigned to.

    Components are keyed by subject + class_level + term (no arm). Any
    ClassSubjectAssignment for that triple grants access, regardless of arm.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return queryset.none()

    combos = (
        assignments_for_teacher(user)
        .values_list('subject_id', 'class_level_id', 'term_id')
        .distinct()
    )
    q = Q()
    has_any = False
    for subject_id, class_level_id, term_id in combos:
        has_any = True
        q |= Q(
            subject_id=subject_id,
            class_level_id=class_level_id,
            term_id=term_id,
        )
    if not has_any:
        return queryset.none()
    return queryset.filter(q)


def filter_scores_for_teacher(queryset, user):
    """
    Restrict Score rows to the teacher's ClassSubjectAssignments.

    Matches component subject/class/term plus the student's active enrollment
    arm (assignments are per-arm).
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return queryset.none()

    combos = assignments_for_teacher(user).values_list(
        'subject_id',
        'class_level_id',
        'arm_id',
        'term_id',
    )
    q = Q()
    has_any = False
    for subject_id, class_level_id, arm_id, term_id in combos:
        has_any = True
        student_ids = Enrollment.objects.filter(
            class_level_id=class_level_id,
            arm_id=arm_id,
            term_id=term_id,
            status=Enrollment.Status.ACTIVE,
        ).values('student_id')
        q |= Q(
            assessment_component__subject_id=subject_id,
            assessment_component__class_level_id=class_level_id,
            assessment_component__term_id=term_id,
            student_id__in=student_ids,
        )
    if not has_any:
        return queryset.none()
    return queryset.filter(q)


class AssessmentComponentViewSet(viewsets.ModelViewSet):
    """
    Admin CRUD for weighted assessment components.

    Extra actions:
    - POST /set-scheme/ — atomically replace a subject/class/term scheme
    - POST /clone-scheme/ — copy a scheme onto another subject/class/term
    """

    queryset = AssessmentComponent.objects.select_related(
        'subject',
        'class_level',
        'term',
        'term__session',
    ).all()
    serializer_class = AssessmentComponentSerializer
    permission_classes = [IsSchoolAdmin]

    def get_queryset(self):
        return _filter_uuid_params(
            super().get_queryset(),
            self.request.query_params,
            (('subject', 'subject_id'), ('class_level', 'class_level_id'), ('term', 'term_id')),
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        remaining = scheme_weight_sum(
            subject_id=instance.subject_id,
            class_level_id=instance.class_level_id,
            term_id=instance.term_id,
            exclude_pk=instance.pk,
        )
        # Empty scheme is allowed; a non-empty remainder must still total 100.
        if remaining != 0 and remaining != WEIGHT_TOTAL_REQUIRED:
            raise ValidationError(
                f'Cannot delete this component: remaining weights would sum to '
                f'{remaining}%, but must equal {WEIGHT_TOTAL_REQUIRED}% '
                f'(or remove the whole scheme via set-scheme).'
            )
        self.perform_destroy(instance)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=['post'], url_path='set-scheme')
    def set_scheme(self, request):
        """
        Atomically set (replace) all components for one subject/class/term.

        Preferred way to create a multi-component 1st CA / 2nd CA / Exam
        scheme in one request so the 100% rule always holds.
        """
        serializer = SetSchemeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        created = serializer.save()
        data = AssessmentComponentSerializer(created, many=True).data
        return Response(
            {
                'count': len(data),
                'results': data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=['post'], url_path='clone-scheme')
    def clone_scheme(self, request):
        """
        Clone components from one subject/class/term onto another
        (e.g. Maths JSS1 Term 1 → English JSS1 Term 1, or Term 1 → Term 2).
        """
        serializer = CloneSchemeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        created = serializer.save()
        data = AssessmentComponentSerializer(created, many=True).data
        return Response(
            {
                'detail': 'Scheme cloned.',
                'count': len(data),
                'results': data,
            },
            status=status.HTTP_201_CREATED,
        )


class MyAssessmentComponentsView(APIView):
    """
    GET /api/assessment/my-components/

    Teacher-scoped read: components for subject/class/term combos covered by
    the caller's ClassSubjectAssignment rows.
    """

    permission_classes = [IsTeacher]

    def get(self, request, *args, **kwargs):
        qs = filter_components_for_teacher(
            AssessmentComponent.objects.select_related(
                'subject',
                'class_level',
                'term',
                'term__session',
            ),
            request.user,
        )

        # Optional narrowing filters (must still be within assignment scope).
        qs = _filter_uuid_params(
            qs,
            request.query_params,
            (('subject', 'subject_id'), ('class_level', 'class_level_id'), ('term', 'term_id')),
        )

        qs = qs.order_by(
            'term__start_date',
            'class_level__name',
            'subject__name',
            'name',
        )
        data = AssessmentComponentSerializer(qs, many=True).data
        return Response({'count': len(data), 'results': data})


class ScoreViewSet(viewsets.ModelViewSet):
    """
    Score entry for assigned teachers (and admin override).

    POST /bulk-upsert/ — idempotent batch upsert with per-entry results.
    """

    serializer_class = ScoreSerializer
    permission_classes = [IsAssignedTeacherOrAdmin]
    http_method_names = ['get', 'post', 'put', 'patch', 'head', 'options']

    def get_queryset(self):
        qs = Score.objects.select_related(
            'student',
            'assessment_component',
            'assessment_component__subject',
            'assessment_component__class_level',
            'assessment_component__term',
            'entered_by',
        ).all()
        membership = resolve_request_membership(self.request)
        if membership is None:
            return qs.none()
        if membership.role == SchoolMembership.Role.ADMIN:
            return qs
        if membership.role == SchoolMembership.Role.TEACHER:
            return filter_scores_for_teacher(qs, self.request.user)
        return qs.none()

    def get_assignment_scope(self, obj):
        """Resolve ClassSubjectAssignment scope for IsAssignedTeacherOrAdmin."""
        return assignment_scope_for_score(
            student=obj.student,
            assessment_component=obj.assessment_component,
        )

    @action(detail=False, methods=['post'], url_path='bulk-upsert')
    def bulk_upsert(self, request):
        """
        Upsert an array of {student_id, assessment_component_id, score}.

        Each entry succeeds or fails independently. Re-submitting the same
        payload is safe (unique student+component; no-op scores skip AuditLog).
        """
        serializer = BulkScoreUpsertSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        results = serializer.save()
        succeeded = sum(1 for r in results if r.get('success'))
        failed = len(results) - succeeded
        http_status = (
            status.HTTP_200_OK
            if failed == 0
            else status.HTTP_207_MULTI_STATUS
            if succeeded > 0
            else status.HTTP_400_BAD_REQUEST
        )
        return Response(
            {
                'count': len(results),
                'succeeded': succeeded,
                'failed': failed,
                'results': results,
            },
            status=http_status,
        )


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Admin read-only view of grade-change audit entries."""

    serializer_class = AuditLogSerializer
    permission_classes = [IsSchoolAdmin]
    queryset = AuditLog.objects.select_related(
        'student',
        'assessment_component',
        'assessment_component__subject',
        'changed_by',
    ).all()

    def get_queryset(self):
        return _filter_uuid_params(
            super().get_queryset(),
            self.request.query_params,
            (
                ('student', 'student_id'),
                ('assessment_component', 'assessment_component_id'),
            ),
        )


class RecomputeClassResultsView(APIView):
    """
    POST /api/assessment/results/recompute/

    Explicit trigger: recompute TermResult for every enrolled student ×
    scheme subject, then TermResultSummary averages + class ranks for the
    given class_level + arm + term.

    Not automatic on Score save or bulk-upsert — teachers finish mark entry,
    then click recompute so ranks stay stable mid-entry.
    """

    permission_classes = [IsAdminOrTeacher]

    def post(self, request, *args, **kwargs):
        serializer = RecomputeClassResultsSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        result = serializer.save()
        summary_data = TermResultSummarySerializer(
            result['summaries'],
            many=True,
        ).data
        return Response(
            {
                'detail': 'Class results recomputed.',
                'class_level': str(result['class_level_id']),
                'arm': str(result['arm_id']),
                'term': str(result['term_id']),
                'students': result['students'],
                'subjects': result['subjects'],
                'term_results_upserted': result['term_results_upserted'],
                'computed_at': result['computed_at'].isoformat(),
                'summaries': summary_data,
            },
            status=status.HTTP_200_OK,
        )


def _log_results_activity(request, action, result, *, count):
    """Record a publish / unpublish in the admin activity log."""
    from academics.models import ActivityLog, Arm, Term

    arm = Arm.objects.select_related('class_level').get(pk=result['arm_id'])
    term = Term.objects.select_related('session').get(pk=result['term_id'])
    ActivityLog.objects.create(
        action=action,
        actor=request.user,
        details={
            'class_level': str(result['class_level_id']),
            'arm': str(result['arm_id']),
            'term': str(result['term_id']),
            'class_label': f'{arm.class_level.name} {arm.name}',
            'term_label': str(term),
            'students': count,
        },
    )


class PublishClassResultsView(APIView):
    """
    POST /api/assessment/results/publish/

    Admin-only release for one class_level + arm + term. Sets
    ``is_published`` and ``published_at`` on every TermResultSummary in
    that group. Email and WhatsApp ``result_published`` notifications are
    queued on commit, and only for summaries that were not already
    published. Teachers and parents cannot call this.

    Missing scores → 400 with ``code: missing_marks`` and the breakdown in
    ``missing_marks``, unless the body has ``allow_missing_marks: true``.
    """

    permission_classes = [IsSchoolAdmin]

    def post(self, request, *args, **kwargs):
        from assessment.services import MissingMarksError

        serializer = PublishClassResultsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = serializer.save(actor=request.user)
        except MissingMarksError as exc:
            missing = dict(exc.missing)
            missing.pop('by_student', None)
            return Response(
                {'detail': exc.messages[0], 'code': 'missing_marks', 'missing_marks': missing},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if result['newly_published_count']:
            detail = 'Results published.'
            _log_results_activity(
                request, 'results_published', result, count=result['newly_published_count'],
            )
        else:
            detail = 'Results were already published.'
        return Response(
            {
                'detail': detail,
                'class_level': str(result['class_level_id']),
                'arm': str(result['arm_id']),
                'term': str(result['term_id']),
                'published_count': result['published_count'],
                'newly_published_count': result['newly_published_count'],
                'students_without_summary': result['students_without_summary'],
                'published_at': result['published_at'].isoformat(),
                'summaries': TermResultSummarySerializer(
                    result['summaries'],
                    many=True,
                ).data,
            },
            status=status.HTTP_200_OK,
        )


class UnpublishClassResultsView(APIView):
    """
    POST /api/assessment/results/unpublish/  {class_level, arm, term}

    Admin-only. Reopens a published class so scores and ranks can be
    corrected; parents stop seeing results until it is published again.
    """

    permission_classes = [IsSchoolAdmin]

    def post(self, request, *args, **kwargs):
        serializer = UnpublishClassResultsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = serializer.save()
        if result['unpublished_count']:
            _log_results_activity(
                request, 'results_unpublished', result, count=result['unpublished_count'],
            )
        return Response(
            {
                'detail': 'Results unpublished.',
                'class_level': str(result['class_level_id']),
                'arm': str(result['arm_id']),
                'term': str(result['term_id']),
                'unpublished_count': result['unpublished_count'],
            },
            status=status.HTTP_200_OK,
        )


class RegenerateReportCardsView(APIView):
    """
    POST /api/assessment/report-cards/regenerate/  {class_level, arm, term}

    Admin-only. Rebuilds the stored report cards of a published class in
    the background (attendance corrections after publish don't do this by
    themselves). Parents keep the current copy until the new one is ready.
    400 if the class isn't published. Returns ``{"queued": n}``.
    """

    permission_classes = [IsSchoolAdmin]
    throttle_classes = [ReportCardRegenerateThrottle]

    def post(self, request, *args, **kwargs):
        serializer = RegenerateReportCardsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = serializer.save()
        _log_results_activity(
            request, 'report_cards_regenerated', result, count=result['queued'],
        )
        return Response(
            {
                'detail': 'Report cards are being regenerated.',
                'class_level': str(result['class_level_id']),
                'arm': str(result['arm_id']),
                'term': str(result['term_id']),
                'queued': result['queued'],
            },
            status=status.HTTP_200_OK,
        )


class StudentTermResultsView(APIView):
    """
    GET /api/assessment/results/student/?student=<uuid>&term=<uuid>

    Returns TermResultSummary + per-subject TermResult breakdown for
    broadsheet / report-card consumption.

    Access: admin (any), teacher (assigned class), parent (linked student).
    Parents receive scores only when the summary ``is_published`` is true.
    Until then the payload has an empty summary and no subject rows.
    Admin and teacher reads include unpublished results.
    """

    permission_classes = [IsAdminOrTeacherOrParent]

    def get(self, request, *args, **kwargs):
        membership = resolve_request_membership(request)

        query = StudentTermResultsQuerySerializer(
            data={
                'student': request.query_params.get('student'),
                'term': request.query_params.get('term'),
            },
            context={'request': request},
        )
        query.is_valid(raise_exception=True)
        student = query.validated_data['student']
        term = query.validated_data['term']

        summary = (
            TermResultSummary.objects.select_related('student', 'term')
            .filter(student=student, term=term)
            .first()
        )
        if membership.role == SchoolMembership.Role.PARENT and (
            summary is None or not summary.is_published
        ):
            return Response(_unpublished_parent_results_payload(student, term))

        subject_results = (
            TermResult.objects.select_related('subject', 'term', 'student')
            .filter(student=student, term=term)
            .order_by('subject__name')
        )
        extras = _results_extras(student, term, summary, subject_results)

        return Response(
            {
                'student': str(student.pk),
                'student_name': f'{student.last_name}, {student.first_name}',
                'admission_number': student.admission_number,
                'term': str(term.pk),
                'term_name': term.name,
                'session_name': term.session.name if term.session_id else '',
                'class_name': extras['class_name'],
                'summary': (
                    {
                        **TermResultSummarySerializer(summary).data,
                        'class_size': extras['class_size'],
                        'position_display': extras['position_display'],
                    }
                    if summary is not None
                    else None
                ),
                'subject_results': [
                    {**row, **extras['by_subject'].get(str(row['subject']), {})}
                    for row in TermResultSerializer(subject_results, many=True).data
                ],
                'grading_scale': extras['grading_scale'],
                'stale_hint': (
                    'Positions and averages are from the last Recompute. They do not '
                    'change by themselves when marks change; click Recompute again.'
                    if summary is not None
                    else "Results for this class haven't been calculated yet. Click Recompute on the Broadsheet (teachers) or Results (admins) page first."
                ),
            }
        )


def _results_extras(student, term, summary, subject_results):
    """
    Class, class size, "1st of 3", grade per subject and the component
    breakdown, for the parent Results page (item 12b).
    """
    from assessment.grading import grade_for, grading_scale, ordinal, scale_rows

    enrollment = (
        Enrollment.objects.filter(student=student, term=term)
        .exclude(status=Enrollment.Status.WITHDRAWN)
        .select_related('class_level', 'arm')
        .first()
    )
    class_size = None
    class_name = None
    if enrollment is not None:
        class_name = f'{enrollment.class_level.name} {enrollment.arm.name}'.strip()
        class_size = Enrollment.objects.filter(
            class_level_id=enrollment.class_level_id,
            arm_id=enrollment.arm_id,
            term=term,
            status=Enrollment.Status.ACTIVE,
        ).count()
    position = summary.class_position if summary is not None else None
    position_display = ordinal(position)
    if position_display and class_size:
        position_display = f'{position_display} of {class_size}'

    scale = grading_scale()
    components = {}
    if enrollment is not None:
        scores = dict(
            Score.objects.filter(
                student=student, assessment_component__term=term,
            ).values_list('assessment_component_id', 'score')
        )
        for comp in AssessmentComponent.objects.filter(
            term=term, class_level_id=enrollment.class_level_id,
        ).order_by('name'):
            raw = scores.get(comp.pk)
            components.setdefault(str(comp.subject_id), []).append({
                'name': comp.name,
                'max_score': str(comp.max_score),
                'weight_percentage': str(comp.weight_percentage),
                'score': str(raw) if raw is not None else None,
            })
    by_subject = {}
    for result in subject_results:
        grade, remark = (
            grade_for(result.computed_score, scale) if result.is_assessed else (None, None)
        )
        by_subject[str(result.subject_id)] = {
            'grade': grade,
            'grade_remark': remark,
            'components': components.get(str(result.subject_id), []),
        }
    return {
        'class_name': class_name,
        'class_size': class_size,
        'position_display': position_display,
        'by_subject': by_subject,
        'grading_scale': scale_rows(scale),
    }


class BroadsheetView(APIView):
    """
    GET /api/assessment/broadsheet/?class_level=&arm=&term=&subject=

    Read-only score grid for one class arm + term:
    - Teacher: only subjects covered by their ClassSubjectAssignment
    - Admin: all subjects with an AssessmentComponent scheme (optional subject)

    Response is table-ready: ``columns`` (components + subject totals) and
    ``rows`` (students) with ``cells[column.key]`` values — no client-side
    weighted-total math required.
    """

    permission_classes = [IsAdminOrTeacher]

    def get(self, request, *args, **kwargs):
        query = BroadsheetQuerySerializer(
            data={
                'class_level': request.query_params.get('class_level'),
                'arm': request.query_params.get('arm'),
                'term': request.query_params.get('term'),
                'subject': request.query_params.get('subject') or None,
            },
            context={'request': request},
        )
        query.is_valid(raise_exception=True)
        payload = query.build()
        membership = query.validated_data['_membership']
        payload['scope'] = membership.role
        return Response(payload)


class TermResultRemarksView(APIView):
    """
    GET /api/assessment/results/remarks/?term=<uuid>

    The students whose remark the caller may write, with the saved remark:
    a teacher's form classes only; an admin's whole term.

    PATCH /api/assessment/results/remarks/

    Edit remarks on an existing TermResultSummary:
    - Teacher: ``teacher_remark`` as form teacher of the student's class
    - Admin: ``admin_remark`` and/or ``teacher_remark`` for any student

    Summary must already exist (from class recompute).
    """

    permission_classes = [IsAdminOrTeacher]

    def get(self, request, *args, **kwargs):
        from academics.models import Term
        from assessment.report_cards import remark_roster

        term_id = request.query_params.get('term')
        try:
            term = Term.objects.get(pk=uuid.UUID(str(term_id)))
        except (ValueError, TypeError, Term.DoesNotExist):
            raise ValidationError({'term': 'A valid term is required.'})
        try:
            rows = remark_roster(request=request, term=term)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc
        return Response({'results': rows})

    def patch(self, request, *args, **kwargs):
        serializer = TermResultRemarksSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        summary = serializer.save()
        return Response(
            TermResultSummarySerializer(summary).data,
            status=status.HTTP_200_OK,
        )


class ReportCardPDFView(APIView):
    """
    GET /api/assessment/report-cards/?student=<uuid>&term=<uuid>

    Downloadable WeasyPrint PDF (``Content-Disposition: attachment``).

    Access: admin (any), teacher (assigned class), parent (linked student).
    Parents receive the PDF only when the summary is published. Admin and
    teacher downloads are available before publication.

    Uses materialized TermResult / TermResultSummary — run recompute for the
    class first or the endpoint returns 404 with a clear message. Attendance
    is compute-on-read; when no daily marks exist the PDF shows
    "Attendance data not available" rather than zeros.
    """

    permission_classes = [IsAdminOrTeacherOrParent]
    throttle_classes = [ReportCardThrottle]

    def get(self, request, *args, **kwargs):
        membership = resolve_request_membership(request)

        query = ReportCardQuerySerializer(
            data={
                'student': request.query_params.get('student'),
                'term': request.query_params.get('term'),
            },
            context={'request': request},
        )
        query.is_valid(raise_exception=True)
        student = query.validated_data['student']
        term = query.validated_data['term']

        published = (
            TermResultSummary.objects.filter(student=student, term=term, is_published=True)
            .only('pk', 'student_id', 'term_id')
            .first()
        )
        if membership.role == SchoolMembership.Role.PARENT and published is None:
            raise NotFound(detail=RESULTS_NOT_PUBLISHED_DETAIL)

        filename = report_card_filename(student, term)
        # Published: the stored card is the record (generated at publish).
        # Permission checks above have already run.
        if published is not None:
            doc = current_document(
                StoredDocument.Kind.REPORT_CARD, published.pk, REPORT_CARD_TEMPLATE_VERSION,
            )
            if doc is not None:
                try:
                    return stored_pdf_response(doc, filename)
                except Exception:
                    logger.exception('Could not read stored report card %s; rendering live', doc.pk)

        try:
            pdf_bytes = render_report_card_pdf(student=student, term=term)
        except DjangoValidationError as exc:
            messages = getattr(exc, 'messages', None) or [str(exc)]
            raise NotFound(detail=messages[0] if len(messages) == 1 else messages)

        # Missing (task not run yet, or older template): store what was just
        # rendered so the next download is served from storage. A storage
        # failure is logged and never fails the download. Unpublished
        # previews are never stored.
        if published is not None:
            try:
                store_report_card(published, pdf_bytes, created_by=request.user)
            except Exception:
                logger.exception('Could not store report card for summary %s', published.pk)
        return pdf_response(pdf_bytes, filename)


class ClassResultsStatusView(APIView):
    """
    GET /api/assessment/results/class/?class_level=&arm=&term= — school admin.

    One row per actively enrolled student: whether a result summary exists,
    the average, class position, whether it is published, and whether
    remarks are written. Drives the admin Results page (recompute /
    publish / unpublish / report cards).
    """

    permission_classes = [IsSchoolAdmin]

    def get(self, request, *args, **kwargs):
        from academics.models import Arm, ClassLevel, Term

        try:
            class_level = ClassLevel.objects.get(pk=request.query_params.get('class_level'))
            arm = Arm.objects.get(pk=request.query_params.get('arm'), class_level=class_level)
            term = Term.objects.select_related('session').get(pk=request.query_params.get('term'))
        except (ClassLevel.DoesNotExist, Arm.DoesNotExist, Term.DoesNotExist, ValueError, DjangoValidationError):
            return Response(
                {'detail': 'Choose a valid class, arm and term.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        enrollments = (
            Enrollment.objects.filter(
                class_level=class_level, arm=arm, term=term, status=Enrollment.Status.ACTIVE,
            )
            .select_related('student')
            .order_by('student__last_name', 'student__first_name')
        )
        summaries = {
            s.student_id: s
            for s in TermResultSummary.objects.filter(
                term=term, student_id__in=[e.student_id for e in enrollments],
            )
        }
        from assessment.services import class_missing_marks, missing_marks_message

        missing = class_missing_marks(class_level=class_level, arm=arm, term=term)
        rows = []
        for e in enrollments:
            summary = summaries.get(e.student_id)
            rows.append(
                {
                    'student': str(e.student_id),
                    'student_name': f'{e.student.last_name}, {e.student.first_name}',
                    'admission_number': e.student.admission_number,
                    'has_summary': summary is not None,
                    'overall_average': str(summary.overall_average)
                    if summary and summary.overall_average is not None else None,
                    'class_position': summary.class_position if summary else None,
                    'is_published': bool(summary and summary.is_published),
                    'has_teacher_remark': bool(summary and summary.teacher_remark),
                    'has_admin_remark': bool(summary and summary.admin_remark),
                    'computed_at': summary.computed_at if summary else None,
                    'missing_marks': missing['by_student'].get(str(e.student_id), 0),
                }
            )
        from assessment.teacher_tools import marks_ready_for_class

        published = sum(1 for r in rows if r['is_published'])
        return Response(
            {
                'class_level_name': class_level.name,
                'arm_name': arm.name,
                'term_name': term.name,
                'session_name': term.session.name,
                'student_count': len(rows),
                'with_summary': sum(1 for r in rows if r['has_summary']),
                'published_count': published,
                'missing_marks': {
                    'missing_scores': missing['missing_scores'],
                    'students_affected': missing['students_affected'],
                    'subjects': missing['subjects'],
                    'message': missing_marks_message(missing),
                },
                'subjects_ready': marks_ready_for_class(class_level=class_level, arm=arm, term=term),
                'rows': sorted(
                    rows,
                    key=lambda r: (r['class_position'] is None, r['class_position'] or 0, r['student_name']),
                ),
            }
        )
