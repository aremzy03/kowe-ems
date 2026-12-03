"""
Receipt resends (item 10h) and bursar reversal requests (item 10i).

Reversal stays admin-only. A bursar who recorded a receipt by mistake asks
for it with a reason; admins are emailed and see the request as a to-do,
then reverse or decline it.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from config.pagination import paginate_list
from finance.models import FinanceAuditLog, Payment, ReversalRequest
from finance.services import audit, notify_school_staff, reverse_manual_payment
from memberships.models import SchoolMembership
from memberships.permissions import IsAdminOrBursar, IsSchoolAdmin


def _person(user):
    if user is None:
        return None
    return user.get_full_name() or user.email


def _payment(pk):
    try:
        return Payment.objects.select_related('invoice__student', 'invoice__term__session').get(pk=pk)
    except (Payment.DoesNotExist, ValueError, DjangoValidationError):
        return None


def _is_admin(request):
    return SchoolMembership.objects.filter(
        user=request.user, role=SchoolMembership.Role.ADMIN, is_active=True,
    ).exists()


class SendReceiptView(APIView):
    """
    POST /api/finance/payments/{id}/send-receipt/ — admin or bursar.

    Sends the payment-confirmed message again (email with the receipt PDF,
    WhatsApp with the receipt number) to every parent linked to the student.
    """

    permission_classes = [IsAdminOrBursar]

    def post(self, request, pk):
        from finance.notifications import _linked_parent_users, queue_payment_confirmed

        payment = _payment(pk)
        if payment is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        if payment.status != Payment.Status.SUCCESS or not payment.receipt_number:
            return Response(
                {'detail': 'Only a successful payment has a receipt to send.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        parents = _linked_parent_users(payment.invoice.student_id)
        if not parents:
            return Response(
                {'detail': 'No parent account is linked to this student yet, so there is no one to send it to.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        queue_payment_confirmed(payment.pk)
        audit(
            FinanceAuditLog.Action.RECEIPT_SENT,
            actor=request.user,
            invoice_id=payment.invoice_id,
            payment_id=payment.pk,
            amount=payment.amount,
            receipt_number=payment.receipt_number,
            recipients=len(parents),
        )
        return Response({
            'detail': f'Receipt {payment.receipt_number} sent to {len(parents)} parent'
                      f'{"" if len(parents) == 1 else "s"}.',
            'recipients': len(parents),
        })


class ReversalRequestSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    requested_by_name = serializers.SerializerMethodField()
    decided_by_name = serializers.SerializerMethodField()
    payment_amount = serializers.DecimalField(source='payment.amount', max_digits=12, decimal_places=2, read_only=True)
    receipt_number = serializers.CharField(source='payment.receipt_number', read_only=True)
    method = serializers.CharField(source='payment.get_method_display', read_only=True, default=None)
    invoice_id = serializers.UUIDField(source='payment.invoice_id', read_only=True)
    student_name = serializers.SerializerMethodField()
    term_name = serializers.SerializerMethodField()
    paid_at = serializers.DateTimeField(source='payment.paid_at', read_only=True)

    class Meta:
        model = ReversalRequest
        fields = (
            'id', 'payment', 'reason', 'status', 'status_label', 'requested_by_name',
            'decided_by_name', 'decided_at', 'decision_note', 'created_at',
            'payment_amount', 'receipt_number', 'method', 'invoice_id', 'student_name',
            'term_name', 'paid_at',
        )
        read_only_fields = fields

    def get_requested_by_name(self, obj):
        return _person(obj.requested_by)

    def get_decided_by_name(self, obj):
        return _person(obj.decided_by)

    def get_student_name(self, obj):
        student = obj.payment.invoice.student
        return f'{student.last_name}, {student.first_name}'

    def get_term_name(self, obj):
        return str(obj.payment.invoice.term)


def _requests():
    return ReversalRequest.objects.select_related(
        'payment__invoice__student', 'payment__invoice__term__session', 'requested_by', 'decided_by',
    )


class _ReasonInput(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class _NoteInput(serializers.Serializer):
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')


class PaymentReversalRequestView(APIView):
    """
    POST   /api/finance/payments/{id}/reversal-request/ {reason} — ask an admin to reverse it.
    DELETE /api/finance/payments/{id}/reversal-request/          — withdraw your own request.
    """

    permission_classes = [IsAdminOrBursar]

    def post(self, request, pk):
        payment = _payment(pk)
        if payment is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = _ReasonInput(data=request.data)
        data.is_valid(raise_exception=True)
        if payment.gateway != Payment.Gateway.MANUAL or payment.status != Payment.Status.SUCCESS:
            return Response(
                {'detail': 'Only a successful cash or transfer receipt can be reversed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            with transaction.atomic():
                row = ReversalRequest.objects.create(
                    payment=payment, reason=data.validated_data['reason'].strip(), requested_by=request.user,
                )
        except IntegrityError:
            return Response(
                {'detail': 'A reversal of this receipt is already waiting for an admin.'},
                status=status.HTTP_409_CONFLICT,
            )
        audit(
            FinanceAuditLog.Action.REVERSAL_REQUESTED,
            actor=request.user,
            invoice_id=payment.invoice_id,
            payment_id=payment.pk,
            amount=payment.amount,
            receipt_number=payment.receipt_number,
            reason=row.reason,
        )
        student = payment.invoice.student
        transaction.on_commit(lambda: notify_school_staff(
            roles=[SchoolMembership.Role.ADMIN],
            subject=f'Reversal requested: receipt {payment.receipt_number}',
            body=(
                f'{_person(request.user)} asked for receipt {payment.receipt_number} '
                f'({payment.amount} for {student.last_name}, {student.first_name}) to be reversed.\n\n'
                f'Reason: {row.reason}\n\n'
                'Reverse it or decline the request from Payments → Reversal requests.\n'
            ),
        ), robust=True)
        return Response(ReversalRequestSerializer(_requests().get(pk=row.pk)).data, status=status.HTTP_201_CREATED)

    def delete(self, request, pk):
        row = _requests().filter(payment_id=pk, status=ReversalRequest.Status.PENDING).first()
        if row is None:
            return Response({'detail': 'No request is waiting for this receipt.'}, status=status.HTTP_404_NOT_FOUND)
        if row.requested_by_id != request.user.pk and not _is_admin(request):
            return Response({'detail': 'Only the person who asked can withdraw it.'}, status=status.HTTP_403_FORBIDDEN)
        row.status = ReversalRequest.Status.WITHDRAWN
        row.decided_by = request.user
        row.decided_at = timezone.now()
        row.save(update_fields=['status', 'decided_by', 'decided_at'])
        return Response(ReversalRequestSerializer(row).data)


class ReversalRequestListView(APIView):
    """GET /api/finance/reversal-requests/?status=pending — admin or bursar (bursars see their own)."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        qs = _requests().order_by('-created_at')
        wanted = (request.query_params.get('status') or '').strip()
        if wanted:
            if wanted not in ReversalRequest.Status.values:
                return Response({'detail': 'Invalid status.'}, status=status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(status=wanted)
        if not _is_admin(request):
            qs = qs.filter(requested_by=request.user)
        return paginate_list(request, qs, ReversalRequestSerializer, view=self)


class ReversalRequestApproveView(APIView):
    """POST /api/finance/reversal-requests/{id}/approve/ {note?} — admin reverses the receipt."""

    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk):
        data = _NoteInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            row = _requests().select_for_update(of=('self',)).filter(pk=pk).first()
            if row is None:
                return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
            if row.status != ReversalRequest.Status.PENDING:
                return Response({'detail': 'This request was already handled.'}, status=status.HTTP_409_CONFLICT)
            note = data.validated_data['note'].strip()
            reason = f'{row.reason} (requested by {_person(row.requested_by)})'
            if note:
                reason = f'{reason}. {note}'
            try:
                reverse_manual_payment(payment=row.payment, reversed_by=request.user, reason=reason)
            except DjangoValidationError as exc:
                detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': exc.messages[0]}
                return Response(detail, status=status.HTTP_400_BAD_REQUEST)
            row.status = ReversalRequest.Status.APPROVED
            row.decided_by = request.user
            row.decided_at = timezone.now()
            row.decision_note = note
            row.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_note'])
        return Response(ReversalRequestSerializer(_requests().get(pk=row.pk)).data)


class ReversalRequestDeclineView(APIView):
    """POST /api/finance/reversal-requests/{id}/decline/ {note} — admin keeps the receipt."""

    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk):
        data = _NoteInput(data=request.data)
        data.is_valid(raise_exception=True)
        note = data.validated_data['note'].strip()
        if not note:
            return Response({'note': ['Say why the receipt stays.']}, status=status.HTTP_400_BAD_REQUEST)
        row = _requests().filter(pk=pk).first()
        if row is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        if row.status != ReversalRequest.Status.PENDING:
            return Response({'detail': 'This request was already handled.'}, status=status.HTTP_409_CONFLICT)
        row.status = ReversalRequest.Status.DECLINED
        row.decided_by = request.user
        row.decided_at = timezone.now()
        row.decision_note = note
        row.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_note'])
        audit(
            FinanceAuditLog.Action.REVERSAL_REQUEST_DECLINED,
            actor=request.user,
            invoice_id=row.payment.invoice_id,
            payment_id=row.payment_id,
            amount=row.payment.amount,
            receipt_number=row.payment.receipt_number,
            note=note,
        )
        return Response(ReversalRequestSerializer(row).data)
