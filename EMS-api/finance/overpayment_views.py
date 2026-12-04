"""Overpayment credit and refunds (item 10d). Admin or bursar; every action is logged."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models import Invoice, OverpaymentResolution
from finance.overpayments import (
    apply_overpayment_credit,
    credit_targets,
    record_overpayment_refund,
    unresolved_overpaid_invoices,
    unresolved_overpayment,
)
from finance.serializers import OverpaymentResolutionSerializer
from memberships.permissions import IsAdminOrBursar


def _money(value):
    return serializers.DecimalField(max_digits=12, decimal_places=2).to_representation(value)


def _error(exc):
    detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': exc.messages[0]}
    return Response(detail, status=status.HTTP_400_BAD_REQUEST)


def _invoice(pk):
    try:
        return Invoice.objects.select_related('student', 'term__session').get(pk=pk)
    except (Invoice.DoesNotExist, ValueError, DjangoValidationError):
        return None


class OverpaidInvoiceListView(APIView):
    """GET /api/finance/overpayments/ — invoices in any term still paid above their total."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        rows = unresolved_overpaid_invoices()
        total = sum((row['overpaid_amount'] for row in rows), start=0)
        return Response({
            'count': len(rows),
            'total': _money(total),
            'results': [
                {
                    **row,
                    'total_amount': _money(row['total_amount']),
                    'amount_paid': _money(row['amount_paid']),
                    'overpaid_amount': _money(row['overpaid_amount']),
                }
                for row in rows
            ],
        })


class InvoiceOverpaymentView(APIView):
    """
    GET /api/finance/invoices/{id}/overpayment/

    What is still overpaid, where it can go (the student's other invoices
    with a balance) and what was already done with it.
    """

    permission_classes = [IsAdminOrBursar]

    def get(self, request, pk):
        invoice = _invoice(pk)
        if invoice is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        history = OverpaymentResolution.objects.filter(source_invoice=invoice).select_related(
            'created_by', 'credit_payment__invoice__term__session',
        )
        return Response({
            'invoice_id': str(invoice.pk),
            'student_name': f'{invoice.student.last_name}, {invoice.student.first_name}',
            'unresolved': _money(unresolved_overpayment(invoice)),
            'targets': [
                {
                    'invoice_id': str(target.pk),
                    'term_name': str(target.term),
                    'total_amount': _money(target.total_amount),
                    'outstanding_amount': _money(outstanding),
                }
                for target, outstanding in credit_targets(invoice)
            ],
            'history': OverpaymentResolutionSerializer(history, many=True).data,
        })


class _CreditInput(serializers.Serializer):
    target_invoice = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    note = serializers.CharField(max_length=300, required=False, allow_blank=True, default='')


class _RefundInput(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    method = serializers.ChoiceField(choices=OverpaymentResolution.RefundMethod.choices)
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    reason = serializers.CharField(max_length=300)


class OverpaymentCreditView(APIView):
    """POST /api/finance/invoices/{id}/overpayment/credit/ {target_invoice, amount, note}"""

    permission_classes = [IsAdminOrBursar]

    def post(self, request, pk):
        source = _invoice(pk)
        if source is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = _CreditInput(data=request.data)
        data.is_valid(raise_exception=True)
        target = _invoice(data.validated_data['target_invoice'])
        if target is None:
            return Response({'target_invoice': ['Invoice not found.']}, status=status.HTTP_400_BAD_REQUEST)
        try:
            resolution = apply_overpayment_credit(
                source=source, target=target, amount=data.validated_data['amount'],
                actor=request.user, note=data.validated_data['note'],
            )
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(OverpaymentResolutionSerializer(resolution).data, status=status.HTTP_201_CREATED)


class OverpaymentRefundView(APIView):
    """POST /api/finance/invoices/{id}/overpayment/refund/ {amount, method, reference, reason}"""

    permission_classes = [IsAdminOrBursar]

    def post(self, request, pk):
        source = _invoice(pk)
        if source is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = _RefundInput(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            resolution = record_overpayment_refund(
                source=source, actor=request.user, **data.validated_data,
            )
        except DjangoValidationError as exc:
            return _error(exc)
        return Response(OverpaymentResolutionSerializer(resolution).data, status=status.HTTP_201_CREATED)
