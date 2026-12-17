"""
API for discounts, invoice cancellation / line edits and unbilled fees.

  GET  /api/finance/adjustments/?term=&status=&student=     admin, bursar
  POST /api/finance/adjustments/                            admin (approved) / bursar (proposed)
  POST /api/finance/adjustments/<id>/approve/               admin
  POST /api/finance/adjustments/<id>/reject/   {note}       admin
  POST /api/finance/adjustments/<id>/remove/   {reason}     admin; bursar for own proposal
  POST /api/finance/invoices/<id>/cancel/      {reason}     admin
  POST /api/finance/invoices/<id>/lines/       {description, amount, reason}   admin
  POST /api/finance/invoices/<id>/lines/<line>/remove/      {reason}           admin
  GET  /api/finance/fee-structures/unbilled/?term=          admin, bursar

Rules live in finance/adjustments.py.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from config.search import student_search_q
from finance import adjustments as svc
from finance.models import FeeAdjustment, FeeStructure, Invoice, InvoiceLineItem
from memberships.models import SchoolMembership
from memberships.permissions import IsAdminOrBursar, IsSchoolAdmin


def _is_admin(request):
    membership = getattr(request, 'membership', None)
    return membership is not None and membership.role == SchoolMembership.Role.ADMIN


def _error(exc):
    detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': exc.messages}
    return Response(detail, status=status.HTTP_400_BAD_REQUEST)


def _reason(request, field='reason'):
    text = str(request.data.get(field) or '').strip()
    if not text:
        raise DjangoValidationError({field: 'Give a reason.'})
    if len(text) > 300:
        raise DjangoValidationError({field: 'Keep it under 300 characters.'})
    return text


def _person(user):
    if user is None:
        return None
    return f'{user.first_name} {user.last_name}'.strip() or user.email


class FeeAdjustmentSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    admission_number = serializers.CharField(source='student.admission_number', read_only=True)
    term_label = serializers.SerializerMethodField()
    fee_name = serializers.CharField(source='fee_structure.name', read_only=True, default=None)
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    description = serializers.CharField(source='describe', read_only=True)
    proposed_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()
    applied = serializers.SerializerMethodField()

    class Meta:
        model = FeeAdjustment
        fields = (
            'id', 'student', 'student_name', 'admission_number', 'term', 'term_label',
            'kind', 'kind_label', 'method', 'value', 'fee_structure', 'fee_name',
            'description', 'reason', 'status', 'status_label', 'proposed_by_name',
            'decided_by_name', 'decided_at', 'decision_note', 'created_at', 'applied',
        )

    def get_student_name(self, obj):
        return f'{obj.student.last_name}, {obj.student.first_name}'

    def get_term_label(self, obj):
        return f'{obj.term.session.name} · {obj.term.name}'

    def get_proposed_by_name(self, obj):
        return _person(obj.proposed_by)

    def get_decided_by_name(self, obj):
        return _person(obj.decided_by)

    def get_applied(self, obj):
        """Taken off an invoice: {invoice_id, amount}, or null (not billed yet / closed)."""
        line = next((li for li in obj.line_items.all() if li.removed_at is None), None)
        if line is None:
            return None
        return {'invoice_id': str(line.invoice_id), 'amount': str(-line.amount)}


class AdjustmentInputSerializer(serializers.Serializer):
    student = serializers.UUIDField()
    term = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=FeeAdjustment.Kind.choices)
    method = serializers.ChoiceField(choices=FeeAdjustment.Method.choices)
    value = serializers.DecimalField(max_digits=12, decimal_places=2)
    fee_structure = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=300)


def _adjustments():
    return FeeAdjustment.objects.select_related(
        'student', 'term__session', 'fee_structure', 'proposed_by', 'decided_by',
    ).prefetch_related('line_items')


class FeeAdjustmentListView(APIView):
    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        qs = _adjustments()
        for param, field in (('term', 'term_id'), ('student', 'student_id'), ('status', 'status')):
            value = (request.query_params.get(param) or '').strip()
            if value:
                try:
                    qs = qs.filter(**{field: value})
                except (DjangoValidationError, ValueError):
                    return Response({param: 'Invalid value.'}, status=400)
        try:
            rows = FeeAdjustmentSerializer(qs[:500], many=True).data
        except DjangoValidationError:
            return Response({'detail': 'Invalid filter.'}, status=400)
        return Response({'count': len(rows), 'results': rows})

    def post(self, request):
        from academics.models import Student, Term

        data_in = AdjustmentInputSerializer(data=request.data)
        data_in.is_valid(raise_exception=True)
        data = data_in.validated_data
        student = Student.objects.filter(pk=data['student']).first()
        term = Term.objects.filter(pk=data['term']).first()
        fee = None
        if data.get('fee_structure'):
            fee = FeeStructure.objects.filter(pk=data['fee_structure']).first()
            if fee is None:
                return Response({'fee_structure': ['Fee not found.']}, status=400)
        if student is None or term is None:
            return Response({'detail': 'Student or term not found.'}, status=400)
        try:
            adjustment = svc.create_adjustment(
                actor=request.user, is_admin=_is_admin(request), student=student, term=term,
                kind=data['kind'], method=data['method'], value=data['value'],
                fee_structure=fee, reason=data['reason'].strip(),
            )
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(
            FeeAdjustmentSerializer(_adjustments().get(pk=adjustment.pk)).data,
            status=status.HTTP_201_CREATED,
        )


class _AdjustmentAction(APIView):
    permission_classes = [IsSchoolAdmin]

    def act(self, request, adjustment):  # pragma: no cover - overridden
        raise NotImplementedError

    def post(self, request, pk):
        adjustment = _adjustments().filter(pk=pk).first()
        if adjustment is None:
            return Response({'detail': 'Not found.'}, status=404)
        try:
            self.act(request, adjustment)
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(FeeAdjustmentSerializer(_adjustments().get(pk=pk)).data)


class FeeAdjustmentApproveView(_AdjustmentAction):
    def act(self, request, adjustment):
        svc.approve_adjustment(adjustment, actor=request.user)


class FeeAdjustmentRejectView(_AdjustmentAction):
    def act(self, request, adjustment):
        svc.reject_adjustment(adjustment, actor=request.user, note=_reason(request, 'note'))


class FeeAdjustmentRemoveView(_AdjustmentAction):
    permission_classes = [IsAdminOrBursar]

    def act(self, request, adjustment):
        if not _is_admin(request) and not (
            adjustment.status == FeeAdjustment.Status.PROPOSED
            and adjustment.proposed_by_id == request.user.pk
        ):
            raise DjangoValidationError(
                {'detail': 'A bursar can only withdraw their own proposal. Ask an admin.'}
            )
        svc.remove_adjustment(adjustment, actor=request.user, reason=_reason(request))


def _invoice_response(invoice_id):
    from finance.serializers import InvoiceDetailSerializer
    from finance.views import _staff_invoice_queryset

    return Response(InvoiceDetailSerializer(_staff_invoice_queryset(with_payments=True).get(pk=invoice_id)).data)


class InvoiceCancelView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk):
        invoice = Invoice.objects.filter(pk=pk).first()
        if invoice is None:
            return Response({'detail': 'Not found.'}, status=404)
        try:
            svc.cancel_invoice(invoice, actor=request.user, reason=_reason(request))
        except DjangoValidationError as exc:
            return _error(exc)
        return _invoice_response(pk)


class InvoiceLineAddView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk):
        invoice = Invoice.objects.filter(pk=pk).first()
        if invoice is None:
            return Response({'detail': 'Not found.'}, status=404)
        try:
            amount = Decimal(str(request.data.get('amount') or ''))
        except InvalidOperation:
            return Response({'amount': ['Enter an amount like 5000 or 5000.50.']}, status=400)
        try:
            svc.add_invoice_line(
                invoice, actor=request.user,
                description=str(request.data.get('description') or '')[:150],
                amount=amount, reason=_reason(request),
            )
        except DjangoValidationError as exc:
            return _error(exc)
        return _invoice_response(pk)


class InvoiceLineRemoveView(APIView):
    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk, line_id):
        line = InvoiceLineItem.objects.filter(pk=line_id, invoice_id=pk).first()
        if line is None:
            return Response({'detail': 'Not found.'}, status=404)
        try:
            svc.remove_invoice_line(line, actor=request.user, reason=_reason(request))
        except DjangoValidationError as exc:
            return _error(exc)
        return _invoice_response(pk)


class UnbilledFeesView(APIView):
    """Fees some active students haven't been billed for yet (current term by default)."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        from academics.models import Term

        search = (request.query_params.get('search') or '').strip()
        if request.query_params.get('all_terms') == '1':
            return Response({'results': _search_all_students(search)})
        term_id = (request.query_params.get('term') or '').strip()
        try:
            term = Term.objects.get(pk=term_id) if term_id else Term.objects.filter(is_active=True).first()
        except (Term.DoesNotExist, DjangoValidationError, ValueError):
            return Response({'detail': 'Term not found.'}, status=404)
        if term is None:
            return Response({'term': None, 'results': [], 'students': 0})
        # Optional class_level / arm: what one Generate run would bill (its preview).
        try:
            rows, students = svc.unbilled_fees(
                term,
                class_level_id=(request.query_params.get('class_level') or '').strip() or None,
                arm_id=(request.query_params.get('arm') or '').strip() or None,
                with_students=True,
            )
        except (DjangoValidationError, ValueError):
            return Response({'detail': 'Class or arm not found.'}, status=400)
        return Response({
            'term': {'id': str(term.pk), 'name': str(term)},
            'results': [{**r, 'amount': f"{r['amount']:.2f}"} for r in rows],
            'students': students,
        })


def _search_all_students(search):
    """Any student, placed this term or not (fee lookup, item 10f); latest class shown."""
    from academics.models import Enrollment, Student

    qs = Student.objects.order_by('last_name', 'first_name')
    if search:
        qs = qs.filter(student_search_q(search))
    students = list(qs[:30])
    latest = {}
    for e in (
        Enrollment.objects.filter(student__in=students)
        .select_related('class_level', 'arm')
        .order_by('student_id', '-term__start_date')
    ):
        latest.setdefault(e.student_id, f'{e.class_level.name} {e.arm.name}'.strip())
    return [
        {
            'id': str(s.pk),
            'name': f'{s.last_name}, {s.first_name}',
            'admission_number': s.admission_number,
            'class_name': latest.get(s.pk, ''),
        }
        for s in students
    ]


class FinanceStudentSearchView(APIView):
    """
    GET /api/finance/students/?term=&search=   admin, bursar

    Students placed in a term (current term by default), for picking who a
    discount is for. Names, admission number and class only; at most 30.
    """

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        from academics.models import Enrollment, Term

        search = (request.query_params.get('search') or '').strip()
        if request.query_params.get('all_terms') == '1':
            return Response({'results': _search_all_students(search)})
        term_id = (request.query_params.get('term') or '').strip()
        try:
            term = Term.objects.get(pk=term_id) if term_id else Term.objects.filter(is_active=True).first()
        except (Term.DoesNotExist, DjangoValidationError, ValueError):
            return Response({'detail': 'Term not found.'}, status=404)
        if term is None:
            return Response({'results': []})
        qs = (
            Enrollment.objects.filter(term=term)
            .select_related('student', 'class_level', 'arm')
            .order_by('student__last_name', 'student__first_name')
        )
        if search:
            qs = qs.filter(student_search_q(search, prefix='student__'))
        seen, rows = set(), []
        for e in qs[:200]:
            if e.student_id in seen:
                continue
            seen.add(e.student_id)
            rows.append({
                'id': str(e.student_id),
                'name': f'{e.student.last_name}, {e.student.first_name}',
                'admission_number': e.student.admission_number,
                'class_name': f'{e.class_level.name} {e.arm.name}'.strip(),
            })
            if len(rows) >= 30:
                break
        return Response({'results': rows})
