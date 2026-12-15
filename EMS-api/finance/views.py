import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Exists, F, OuterRef, Prefetch, ProtectedError
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from config import analytics

from academics.parent_access import (
    filter_queryset_for_parent_student_access,
    parent_has_link_to_student,
)
from accounts.throttles import (
    BankResolveThrottle,
    GatewayCheckThrottle,
    PaymentInitThrottle,
    ReceiptThrottle,
)
from config.pagination import paginate_list
from config.search import student_search_q
from finance.models import (
    FeeStructure,
    FinanceAuditLog,
    Invoice,
    Payment,
    PaymentCheckout,
    SchoolPaymentAccount,
)
from finance.paystack import PaystackError
from finance.serializers import (
    FeeStructureSerializer,
    FinanceAuditLogSerializer,
    ParentInvoiceSerializer,
    ParentPaymentSerializer,
    ReversePaymentSerializer,
    InitializePaymentSerializer,
    InvoiceDetailSerializer,
    InvoiceGenerateSerializer,
    InvoiceSerializer,
    PaymentAccountOnboardSerializer,
    PaymentSerializer,
    RecordManualPaymentSerializer,
    SchoolPaymentAccountSerializer,
    VerifyPaymentSerializer,
)
from finance.services import (
    OnlinePaymentsUnavailable,
    audit,
    reverse_manual_payment,
    PaymentAccountExists,
    PaymentAmountMismatch,
    can_submit_payment_account,
    collection_dashboard_for_term,
    current_active_term,
    generate_invoices_for_all_classes,
    generate_invoices_for_class_term,
    initialize_invoice_payment,
    initialize_invoices_payment,
    onboard_school_payment_account,
    payment_account_pair,
    paid_amount_annotation,
    record_manual_payment,
    verify_and_apply_payment,
)
from memberships.permissions import IsAdminOrBursar, IsParent, IsSchoolAdmin


def _invoice_payments_prefetch():
    return Prefetch(
        'payments',
        queryset=Payment.objects.select_related(
            'initiated_by',
            'recorded_by',
        ).prefetch_related('reversal_requests__requested_by').order_by('-created_at'),
    )


def _staff_invoice_queryset(*, with_payments=False):
    qs = (
        Invoice.objects.select_related('student', 'term', 'term__session')
        .prefetch_related('line_items__fee_structure')
        .annotate(amount_paid_total=paid_amount_annotation())
    )
    if with_payments:
        qs = qs.prefetch_related(
            _invoice_payments_prefetch(),
            'line_items__added_by', 'line_items__removed_by',
        ).select_related('cancelled_by')
    return qs


def _staff_payment_queryset():
    return Payment.objects.select_related(
        'invoice',
        'invoice__student',
        'invoice__term',
        'invoice__term__session',
        'initiated_by',
        'recorded_by',
    ).prefetch_related('reversal_requests__requested_by').order_by('-created_at')


class PaymentAccountChangeRequestView(APIView):
    """
    POST   /api/finance/payment-account/change-request/  {reason}  ask to change bank details
    DELETE /api/finance/payment-account/change-request/            withdraw the request

    School admin only. The approved account keeps taking payments until a
    replacement is approved. The school can submit one once the platform
    team releases the account. Withdrawing also drops a replacement that is
    still waiting for approval.
    """

    permission_classes = [IsSchoolAdmin]

    def post(self, request):
        from finance.services import PaymentAccountChangeError, request_payment_account_change

        reason = str(request.data.get('reason') or '').strip()
        if not reason:
            return Response({'reason': ['Say why the account needs to change.']}, status=400)
        if len(reason) > 500:
            return Response({'reason': ['Keep it under 500 characters.']}, status=400)
        try:
            account = request_payment_account_change(requested_by=request.user, note=reason)
        except PaymentAccountChangeError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(SchoolPaymentAccountSerializer(account).data)

    def delete(self, request):
        from finance.services import PaymentAccountChangeError, withdraw_payment_account_change

        try:
            account = withdraw_payment_account_change(withdrawn_by=request.user)
        except PaymentAccountChangeError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(SchoolPaymentAccountSerializer(account).data)


class SettlementBankListView(APIView):
    """
    GET /api/finance/banks/ — banks a school can settle to. School admin.

    ``{"results": [{"code": "058", "name": "Guaranty Trust Bank"}, …]}``,
    sorted by name. Paystack's list, cached for a day.
    """

    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        from finance.banks import settlement_banks

        try:
            banks = settlement_banks()
        except PaystackError as exc:
            return Response({'detail': exc.message}, status=status.HTTP_502_BAD_GATEWAY)
        return Response({'results': banks})


class PaymentAccountLookupSerializer(serializers.Serializer):
    bank_code = serializers.RegexField(
        r'^\d{3,10}$', error_messages={'invalid': 'Choose a bank from the list.'},
    )
    account_number = serializers.RegexField(
        r'^\d{10}$',
        error_messages={'invalid': 'Nigerian account numbers are 10 digits.'},
    )


class PaymentAccountLookupView(APIView):
    """
    POST /api/finance/payment-account/lookup/ {bank_code, account_number}

    School admin. Returns ``{account_name, bank_code, bank_name,
    account_number}``: the name the bank holds, shown for the admin to
    confirm before submitting. Only while the school may submit details: no
    settlement account yet, or released for a change (409 otherwise).
    Throttled per user. Saves nothing.
    """

    permission_classes = [IsSchoolAdmin]
    throttle_classes = [BankResolveThrottle]

    def post(self, request):
        from finance.banks import (
            AccountNotFound,
            LookupLimited,
            bank_name_for,
            lookup_account_name,
        )
        from finance.paystack import is_test_key

        serializer = PaymentAccountLookupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not can_submit_payment_account(*payment_account_pair()):
            return Response(
                {'detail': 'This school already has a settlement account.'},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            name = lookup_account_name(
                bank_code=data['bank_code'], account_number=data['account_number'],
            )
        except AccountNotFound:
            return Response(
                {
                    'account_number': [
                        "We couldn't find this account at that bank. "
                        'Check the number and the bank.'
                    ]
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except LookupLimited:
            if is_test_key():
                detail = (
                    "Paystack's test mode only checks 3 real bank accounts a day, "
                    'and that limit is used up. Choose "Paystack Test Bank (test mode)" '
                    'to check any number, or try a real bank tomorrow.'
                )
            else:
                detail = 'Paystack is limiting account checks right now. Try again in a few minutes.'
            return Response({'detail': detail}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except PaystackError as exc:
            return Response({'detail': exc.message}, status=status.HTTP_502_BAD_GATEWAY)
        return Response(
            {
                'account_name': name,
                'account_number': data['account_number'],
                'bank_code': data['bank_code'],
                'bank_name': bank_name_for(data['bank_code']),
            }
        )


class SchoolPaymentAccountView(APIView):
    """
    GET  /api/finance/payment-account/ — current state (masked). Admin or bursar.
    POST /api/finance/payment-account/ — school admin only, with a fresh
         ``totp_code`` from a confirmed authenticator regardless of
         REQUIRE_ADMIN_2FA (audit C-2). Server resolves the account with
         Paystack, creates the split subaccount, and stores it pending
         platform approval. Online checkout stays off until approved, or
         keeps using the current account when this one replaces it.

    GET returns the account taking payments as ``account`` and, while a
    replacement waits for approval, that one as ``replacement``. A first
    account waiting for approval is ``account``.
    """

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsSchoolAdmin()]
        return [IsAdminOrBursar()]

    def get(self, request):
        active, pending = payment_account_pair()
        account = active or pending
        if account is None:
            return Response(
                {
                    'onboarded': False,
                    'detail': (
                        'No payment account yet. Online fee payments are '
                        'disabled until bank details are verified.'
                    ),
                }
            )
        replacement = pending if active is not None else None
        return Response(
            {
                'onboarded': True,
                'account': SchoolPaymentAccountSerializer(account).data,
                'replacement': (
                    SchoolPaymentAccountSerializer(replacement).data
                    if replacement is not None
                    else None
                ),
            }
        )

    def post(self, request):
        from accounts.two_factor import get_confirmed_totp_device

        serializer = PaymentAccountOnboardSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # Answer "already exists" before the TOTP step: it makes no gateway
        # call and reveals nothing GET does not already show.
        if not can_submit_payment_account(*payment_account_pair()):
            return Response(
                {
                    'detail': (
                        'A payment account already exists for this school. '
                        'Use "Request a change" to change bank details.'
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        device = get_confirmed_totp_device(request.user)
        if device is None:
            return Response(
                {
                    'detail': (
                        'Set up two-factor authentication before adding a '
                        'settlement account.'
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        if not device.verify_token(data['totp_code']):
            return Response(
                {'totp_code': ['Invalid authentication code.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            account = onboard_school_payment_account(
                bank_code=data['bank_code'],
                account_number=data['account_number'],
                created_by=request.user,
                expected_account_name=data.get('account_name') or None,
            )
        except PaymentAccountExists as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        except PaystackError as exc:
            # 4xx from Paystack (e.g. unresolvable account number) is the
            # caller's problem; anything else is a gateway failure.
            gateway_client_error = (
                exc.status_code is not None and 400 <= exc.status_code < 500
            )
            return Response(
                {'detail': exc.message},
                status=status.HTTP_400_BAD_REQUEST
                if gateway_client_error
                else status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            SchoolPaymentAccountSerializer(account).data,
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
# Fee structures and invoicing (Prompt 2)
# ---------------------------------------------------------------------------


def _looks_like_uuid(value):
    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError):
        return False
    return True


class FeeStructureViewSet(viewsets.ModelViewSet):
    """Full CRUD for fee items — school admin or bursar."""

    queryset = FeeStructure.objects.select_related(
        'class_level',
        'term',
        'term__session',
    ).annotate(billed_count=Count('invoice_line_items')).all()
    serializer_class = FeeStructureSerializer
    permission_classes = [IsAdminOrBursar]

    def get_queryset(self):
        qs = super().get_queryset()
        term = self.request.query_params.get('term')
        if term and _looks_like_uuid(term):
            qs = qs.filter(term_id=term)
        return qs

    @action(detail=False, methods=['post'], url_path='bulk')
    def bulk(self, request):
        """
        POST /api/finance/fee-structures/bulk/
        {term, name, amount, is_optional, class_levels: [id]}

        The same fee for many classes, one fee item per class. A class that
        already has a fee with this name in the term is skipped.
        """
        from academics.models import ClassLevel
        from finance.fee_bulk import add_fee_to_classes

        ids = request.data.get('class_levels')
        if not isinstance(ids, list) or not ids or not all(_looks_like_uuid(i) for i in ids):
            return Response({'class_levels': 'Choose at least one class.'}, status=status.HTTP_400_BAD_REQUEST)
        levels = list(ClassLevel.objects.filter(pk__in=ids))
        if len(levels) != len(set(map(str, ids))):
            return Response(
                {'class_levels': 'A class no longer exists. Refresh and try again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        check = FeeStructureSerializer(data={
            'term': request.data.get('term'), 'name': request.data.get('name'),
            'amount': request.data.get('amount'), 'is_optional': request.data.get('is_optional', False),
            'class_level': str(levels[0].pk),
        })
        if not check.is_valid():
            return Response(check.errors, status=status.HTTP_400_BAD_REQUEST)
        data = check.validated_data
        result = add_fee_to_classes(
            term=data['term'], class_levels=levels, name=data['name'].strip(),
            amount=data['amount'], is_optional=data.get('is_optional', False), actor=request.user,
        )
        return Response(result, status=status.HTTP_201_CREATED if result['created'] else status.HTTP_200_OK)

    @action(detail=False, methods=['get'], url_path='coverage')
    def coverage(self, request):
        """
        GET /api/finance/fee-structures/coverage/?term=<id>

        Classes with students this term, and those of them with no required
        fee: what the setup checklist counts.
        """
        from academics.models import Term
        from finance.fee_bulk import fee_coverage

        term_id = request.query_params.get('term')
        term = Term.objects.filter(pk=term_id).first() if _looks_like_uuid(term_id) else None
        if term is None:
            return Response({'term': 'Choose a term.'}, status=status.HTTP_400_BAD_REQUEST)
        result = fee_coverage(term)
        return Response({
            'in_use': [str(level.pk) for level in result['in_use']],
            'missing': [str(level.pk) for level in result['missing']],
        })

    @action(detail=False, methods=['post'], url_path='copy')
    def copy(self, request):
        """POST /api/finance/fee-structures/copy/ {from_term, to_term}: carry another term's fees over."""
        from academics.models import Term
        from finance.fee_bulk import copy_term_fees

        ids = [request.data.get('from_term'), request.data.get('to_term')]
        terms = {str(t.pk): t for t in Term.objects.filter(pk__in=[i for i in ids if _looks_like_uuid(i)])}
        source, target = terms.get(str(ids[0])), terms.get(str(ids[1]))
        if source is None or target is None or source.pk == target.pk:
            return Response({'detail': 'Choose two different terms.'}, status=status.HTTP_400_BAD_REQUEST)
        result = copy_term_fees(source=source, target=target, actor=request.user)
        return Response(result, status=status.HTTP_201_CREATED if result['copied'] else status.HTTP_200_OK)

    def _audit(self, action, instance, **extra):
        audit(
            action,
            actor=self.request.user,
            amount=instance.amount,
            fee_structure=instance.pk,
            name=instance.name,
            term=instance.term_id,
            class_level=instance.class_level_id,
            **extra,
        )

    def perform_create(self, serializer):
        instance = serializer.save()
        self._audit(FinanceAuditLog.Action.FEE_STRUCTURE_CREATED, instance)

    def perform_update(self, serializer):
        before = serializer.instance.amount
        instance = serializer.save()
        self._audit(
            FinanceAuditLog.Action.FEE_STRUCTURE_UPDATED, instance, previous_amount=before,
        )

    def perform_destroy(self, instance):
        snapshot = FeeStructure(
            pk=instance.pk,
            name=instance.name,
            amount=instance.amount,
            term_id=instance.term_id,
            class_level_id=instance.class_level_id,
        )
        instance.delete()
        self._audit(FinanceAuditLog.Action.FEE_STRUCTURE_DELETED, snapshot)

    def destroy(self, request, *args, **kwargs):
        # PROTECT on InvoiceLineItem.fee_structure: a fee referenced by an
        # issued invoice is part of the billing audit trail and cannot be
        # deleted out from under it.
        try:
            return super().destroy(request, *args, **kwargs)
        except ProtectedError:
            return Response(
                {
                    'detail': (
                        'This fee structure is referenced by issued invoices '
                        'and cannot be deleted.'
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )


class InvoiceGenerateView(APIView):
    """
    POST /api/finance/invoices/generate/ — admin or bursar.

    With ``class_level``, bills every actively enrolled student in that
    class and term (only one arm's students when ``arm`` is also sent). Without it, bills every class in the term. A fee
    already on a line item for that student and term is not billed again.
    """

    permission_classes = [IsAdminOrBursar]

    def post(self, request):
        serializer = InvoiceGenerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        term = serializer.validated_data['term']
        class_level = serializer.validated_data.get('class_level')
        try:
            if class_level is None:
                result = generate_invoices_for_all_classes(term=term)
            else:
                result = generate_invoices_for_class_term(
                    class_level=class_level,
                    term=term,
                    arm=serializer.validated_data.get('arm'),
                )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        # Here, not in the services: "all classes" runs the class function
        # once per class, and this is one admin action.
        analytics.capture_actor_on_commit(
            'invoices_generated',
            actor=request.user,
            request=request,
            properties={
                'term_id': str(term.pk),
                'invoice_count': len(result['created']),
                'scope': 'all' if class_level is None else 'class',
            },
        )

        created = (
            Invoice.objects.filter(pk__in=[inv.pk for inv in result['created']])
            .select_related('student', 'term', 'term__session')
            .prefetch_related('line_items__fee_structure')
            .annotate(amount_paid_total=paid_amount_annotation())
        )
        return Response(
            {
                'created_count': len(result['created']),
                'skipped_count': len(result['skipped_student_ids']),
                'skipped_student_ids': [
                    str(sid) for sid in result['skipped_student_ids']
                ],
                'invoices': InvoiceSerializer(created, many=True).data,
            },
            status=status.HTTP_201_CREATED
            if result['created']
            else status.HTTP_200_OK,
        )


class StaffInvoiceListView(APIView):
    """
    GET /api/finance/invoices/ — admin or bursar.

    Every invoice in the current tenant schema (the connection is already
    on that schema; this view does not route by Host). Optional
    ``?term=<uuid>``, ``?class_level=<uuid>``, ``?student=<uuid>`` and
    ``?search=`` (student name or admission number) narrow the list. Invoice
    has no class of its own, so class matches the student's enrollment for
    the invoice's term.
    """

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        qs, error = filtered_staff_invoices(request)
        if error is not None:
            return error
        return paginate_list(
            request, qs.order_by('-created_at'), InvoiceSerializer, view=self,
        )


def filtered_staff_invoices(request):
    """
    Staff invoice queryset narrowed by ``?term=`` and ``?class_level=``.

    Returns ``(queryset, None)`` or ``(None, error_response)``. Shared by the
    list and its CSV export so both show the same rows.
    """
    from academics.models import ClassLevel, Enrollment, Term

    qs = _staff_invoice_queryset()

    term_id = (request.query_params.get('term') or '').strip()
    if term_id:
        try:
            term = Term.objects.get(pk=term_id)
        except (Term.DoesNotExist, ValueError, DjangoValidationError):
            return None, Response(
                {'detail': 'Term not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        qs = qs.filter(term=term)

    class_level_id = (request.query_params.get('class_level') or '').strip()
    if class_level_id:
        try:
            class_level = ClassLevel.objects.get(pk=class_level_id)
        except (ClassLevel.DoesNotExist, ValueError, DjangoValidationError):
            return None, Response(
                {'detail': 'Class level not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        # Exists, not a join: a join would multiply amount_paid_total
        # when a student has more than one matching enrollment row.
        enrolled_here = Enrollment.objects.filter(
            class_level=class_level,
            student_id=OuterRef('student_id'),
            term_id=OuterRef('term_id'),
        )
        qs = qs.filter(Exists(enrolled_here))

    student_id = (request.query_params.get('student') or '').strip()
    if student_id:
        try:
            uuid.UUID(student_id)
        except ValueError:
            return None, Response(
                {'student': ['Must be a valid id.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        qs = qs.filter(student_id=student_id)

    search = (request.query_params.get('search') or '').strip()
    if search:
        qs = qs.filter(student_search_q(search, prefix='student__'))

    # ?balance=outstanding — only invoices with something still to pay (arrears links).
    if (request.query_params.get('balance') or '').strip() == 'outstanding':
        qs = qs.exclude(status__in=[Invoice.Status.CANCELLED, Invoice.Status.PAID]).filter(
            amount_paid_total__lt=F('total_amount'),
        )
    return qs, None


class StaffInvoiceDetailView(APIView):
    """
    GET /api/finance/invoices/{id}/ — admin or bursar.

    Same InvoiceSerializer fields as the list, plus nested ``payments``
    (pending, success, and failed). Invoice ``status`` / ``amount_paid``
    still count SUCCESS rows only.
    """

    permission_classes = [IsAdminOrBursar]

    def get(self, request, pk):
        try:
            invoice = _staff_invoice_queryset(with_payments=True).get(pk=pk)
        except (Invoice.DoesNotExist, ValueError, DjangoValidationError):
            return Response(
                {'detail': 'Not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(InvoiceDetailSerializer(invoice).data)


class MyInvoicesView(APIView):
    """
    GET /api/finance/my-invoices/ — parent only.

    Itemized invoices (with current payment status and nested payments) for
    students the parent is linked to via StudentGuardianLink. Parents with
    no links get an empty list — no leakage of other students' billing.
    Invoice ``status`` / ``amount_paid`` still count SUCCESS rows only.
    """

    permission_classes = [IsParent]

    def get(self, request):
        qs = (
            filter_queryset_for_parent_student_access(
                Invoice.objects.exclude(status=Invoice.Status.CANCELLED),
                request.user,
                student_field='student_id',
            )
            .select_related('student', 'term', 'term__session')
            .prefetch_related(
                'line_items__fee_structure',
                _invoice_payments_prefetch(),
            )
            .annotate(amount_paid_total=paid_amount_annotation())
            .order_by('-created_at')
        )
        # Parent shape: no staff emails / IDs / internal notes (audit M-6).
        return paginate_list(request, qs, ParentInvoiceSerializer, view=self)


class InitializePaymentView(APIView):
    """
    POST /api/finance/payments/initialize/ — parent only.

    Starts Paystack checkout for a linked student's invoice. Returns
    authorization_url; does NOT mark the invoice or payment as paid.
    Blocked when the school has no active SchoolPaymentAccount.
    """

    permission_classes = [IsParent]
    throttle_classes = [PaymentInitThrottle]

    def post(self, request):
        serializer = InitializePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoices = serializer.validated_data.get('invoices') or []
        if invoices:
            return self._initialize_many(request, invoices)

        invoice = serializer.validated_data['invoice']

        # 404 rather than 403 so invoice IDs of other students don't leak.
        if not parent_has_link_to_student(request.user, invoice.student_id):
            return Response(
                {'detail': 'Not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            payment, gateway_data = initialize_invoice_payment(
                invoice=invoice,
                parent=request.user,
                amount=serializer.validated_data.get('amount'),
            )
        except OnlinePaymentsUnavailable as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        except PaystackError as exc:
            gateway_client_error = (
                exc.status_code is not None and 400 <= exc.status_code < 500
            )
            return Response(
                {'detail': exc.message},
                status=status.HTTP_400_BAD_REQUEST
                if gateway_client_error
                else status.HTTP_502_BAD_GATEWAY,
            )

        invoice.refresh_from_db()
        return Response(
            {
                'authorization_url': gateway_data['authorization_url'],
                'access_code': gateway_data.get('access_code'),
                'reference': payment.reference,
                'amount': str(payment.amount),
                'payment_id': str(payment.id),
                'invoice': str(invoice.id),
                'invoice_status': invoice.status,
                'payment_status': payment.status,
            },
            status=status.HTTP_201_CREATED,
        )

    def _initialize_many(self, request, invoices):
        """One Paystack charge for every selected invoice's outstanding balance."""
        # 404 if any student is not linked, so other families' invoice IDs
        # are not confirmed and nothing is created.
        for invoice in invoices:
            if not parent_has_link_to_student(request.user, invoice.student_id):
                return Response(
                    {'detail': 'Not found.'},
                    status=status.HTTP_404_NOT_FOUND,
                )
        try:
            checkout, payments, gateway_data = initialize_invoices_payment(
                invoices=invoices,
                parent=request.user,
            )
        except OnlinePaymentsUnavailable as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        except PaystackError as exc:
            gateway_client_error = (
                exc.status_code is not None and 400 <= exc.status_code < 500
            )
            return Response(
                {'detail': exc.message},
                status=status.HTTP_400_BAD_REQUEST
                if gateway_client_error
                else status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {
                'authorization_url': gateway_data['authorization_url'],
                'access_code': gateway_data.get('access_code'),
                'reference': checkout.reference,
                'amount': str(checkout.amount),
                'payment_id': str(checkout.id),
                'invoice': None,
                'invoices': [str(payment.invoice_id) for payment in payments],
                'invoice_status': None,
                'payment_status': checkout.status,
            },
            status=status.HTTP_201_CREATED,
        )


class VerifyPaymentView(APIView):
    """
    POST /api/finance/payments/verify/ — parent only.

    Return-flow check after Paystack checkout. Does not trust the
    frontend redirect: calls ``verify_and_apply_payment(reference)``,
    the same function Prompt 5's webhook will use. Idempotent for an
    already-SUCCESS reference.
    """

    permission_classes = [IsParent]

    def post(self, request):
        serializer = VerifyPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reference = serializer.validated_data['reference']

        payment = (
            Payment.objects.select_related('invoice')
            .filter(reference=reference)
            .first()
        )
        checkout = None
        if payment is None:
            checkout = (
                PaymentCheckout.objects.filter(reference=reference)
                .prefetch_related('payments__invoice')
                .first()
            )
        if payment is None and checkout is None:
            return Response(
                {'detail': 'Not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        # 404 rather than 403 so references for other students don't leak.
        if payment is not None:
            linked = parent_has_link_to_student(
                request.user, payment.invoice.student_id
            )
        else:
            student_ids = {row.invoice.student_id for row in checkout.payments.all()}
            linked = bool(student_ids) and all(
                parent_has_link_to_student(request.user, student_id)
                for student_id in student_ids
            )
        if not linked:
            return Response(
                {'detail': 'Not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            applied = verify_and_apply_payment(reference)
        except (Payment.DoesNotExist, PaymentCheckout.DoesNotExist):
            return Response(
                {'detail': 'Not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        except PaymentAmountMismatch as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        except PaystackError as exc:
            gateway_client_error = (
                exc.status_code is not None and 400 <= exc.status_code < 500
            )
            return Response(
                {'detail': exc.message},
                status=status.HTTP_400_BAD_REQUEST
                if gateway_client_error
                else status.HTTP_502_BAD_GATEWAY,
            )

        if isinstance(applied, PaymentCheckout):
            rows = list(applied.payments.select_related('invoice'))
            return Response(
                {
                    'reference': applied.reference,
                    'payment_id': str(applied.id),
                    'amount': str(applied.amount),
                    'payment_status': applied.status,
                    'paid_at': applied.paid_at,
                    'invoice': None,
                    'invoices': [
                        {
                            'invoice': str(row.invoice_id),
                            'amount': str(row.amount),
                            'invoice_status': row.invoice.status,
                        }
                        for row in rows
                    ],
                    'invoice_status': None,
                    'receipts': _receipts_payload(rows),
                }
            )

        invoice = applied.invoice
        invoice.refresh_from_db()
        return Response(
            {
                'reference': applied.reference,
                'payment_id': str(applied.id),
                'amount': str(applied.amount),
                'payment_status': applied.status,
                'paid_at': applied.paid_at,
                'invoice': str(invoice.id),
                'invoice_status': invoice.status,
                'receipts': _receipts_payload([applied]),
            }
        )


def _receipts_payload(payments):
    """One entry per numbered receipt (a combined checkout has one per invoice)."""
    return [
        {
            'payment_id': str(p.id),
            'receipt_number': p.receipt_number,
            'amount': str(p.amount),
        }
        for p in payments
        if p.receipt_number
    ]


class RecordManualPaymentView(APIView):
    """
    POST /api/finance/payments/manual/ — admin or bursar.

    Records cash or bank transfer against an invoice. Creates a SUCCESS
    Payment with gateway='manual' (no Paystack verify). Invoice status is
    updated inside ``record_manual_payment`` via the shared status writer.
    Available even when the school has no SchoolPaymentAccount.
    """

    permission_classes = [IsAdminOrBursar]

    def post(self, request):
        serializer = RecordManualPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            payment = record_manual_payment(
                invoice=data['invoice'],
                amount=data['amount'],
                method=data['method'],
                recorded_by=request.user,
                notes=data.get('notes') or '',
                idempotency_key=data.get('idempotency_key'),
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        created = not getattr(payment, 'replayed', False)
        invoice = payment.invoice
        invoice.refresh_from_db()
        return Response(
            {
                'reference': payment.reference,
                'payment_id': str(payment.id),
                'receipt_number': payment.receipt_number,
                'amount': str(payment.amount),
                'payment_status': payment.status,
                'gateway': payment.gateway,
                'method': payment.method,
                'paid_at': payment.paid_at,
                'notes': payment.notes,
                'invoice': str(invoice.id),
                'invoice_status': invoice.status,
                'recorded_by': str(payment.recorded_by_id),
                'replayed': not created,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ReversePaymentView(APIView):
    """
    POST /api/finance/payments/{id}/reverse/  {reason} — school admin only.

    Voids a manual cash/transfer receipt recorded in error (audit M-7).
    The payment stays in the ledger with status ``reversed``.
    """

    permission_classes = [IsSchoolAdmin]

    def post(self, request, pk):
        serializer = ReversePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payment = Payment.objects.get(pk=pk)
        except (Payment.DoesNotExist, ValueError, DjangoValidationError):
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            payment = reverse_manual_payment(
                payment=payment,
                reversed_by=request.user,
                reason=serializer.validated_data['reason'],
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else str(exc)
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        payment = _staff_payment_queryset().get(pk=payment.pk)
        return Response(PaymentSerializer(payment).data)


class FinanceAuditLogListView(APIView):
    """
    GET /api/finance/audit-logs/ — admin or bursar. Newest first.

    Optional ``?action=``, ``?invoice=``, ``?payment=``.
    """

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        import uuid as _uuid

        qs = FinanceAuditLog.objects.select_related('actor').order_by('-created_at')
        action = (request.query_params.get('action') or '').strip()
        if action:
            if action not in FinanceAuditLog.Action.values:
                return Response({'detail': 'Invalid action.'}, status=status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(action=action)
        for param, field in (('invoice', 'invoice_id'), ('payment', 'payment_id')):
            raw = (request.query_params.get(param) or '').strip()
            if raw:
                try:
                    qs = qs.filter(**{field: _uuid.UUID(raw)})
                except ValueError:
                    return Response(
                        {'detail': f'Invalid {param}.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
        return paginate_list(request, qs, FinanceAuditLogSerializer, view=self)


class StaffPaymentListView(APIView):
    """
    GET /api/finance/payments/ — admin or bursar.

    Ledger of every payment in the current tenant schema (pending Paystack
    checkouts included). Create stays on initialize / manual; there is no
    DELETE. Optional ``?invoice=``, ``?status=``, ``?term=``.
    """

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        qs, error = filtered_staff_payments(request)
        if error is not None:
            return error
        return paginate_list(request, qs, PaymentSerializer, view=self)


def filtered_staff_payments(request):
    """
    Staff payment ledger narrowed by ``?invoice=``, ``?status=``, ``?term=``.

    Returns ``(queryset, None)`` or ``(None, error_response)``; shared by the
    list and its CSV export.
    """
    from academics.models import Term

    qs = _staff_payment_queryset()

    invoice_id = (request.query_params.get('invoice') or '').strip()
    if invoice_id:
        try:
            invoice = Invoice.objects.get(pk=invoice_id)
        except (Invoice.DoesNotExist, ValueError, DjangoValidationError):
            return None, Response(
                {'detail': 'Invoice not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        qs = qs.filter(invoice=invoice)

    payment_status = (request.query_params.get('status') or '').strip()
    if payment_status:
        if payment_status not in Payment.Status.values:
            return None, Response(
                {'detail': 'Invalid status.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        qs = qs.filter(status=payment_status)

    term_id = (request.query_params.get('term') or '').strip()
    if term_id:
        try:
            term = Term.objects.get(pk=term_id)
        except (Term.DoesNotExist, ValueError, DjangoValidationError):
            return None, Response(
                {'detail': 'Term not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        qs = qs.filter(invoice__term=term)
    return qs, None


def _receipt_response(payment, user=None):
    """Stream the stored receipt (or render, store and return it).

    Callers have already checked permissions."""
    from documents.services import pdf_response
    from finance.receipts import receipt_filename, receipt_pdf_bytes

    return pdf_response(receipt_pdf_bytes(payment, created_by=user), receipt_filename(payment))


class CheckGatewayPaymentView(APIView):
    """
    POST /api/finance/payments/{id}/check-gateway/ — admin or bursar.

    "Check with Paystack" for an online payment stuck on pending (or one
    marked failed that the parent says went through). Credits the invoice
    if Paystack confirms payment; see ``check_online_payment_with_gateway``.
    Every check is written to the finance log.
    """

    permission_classes = [IsAdminOrBursar]
    throttle_classes = [GatewayCheckThrottle]

    def post(self, request, pk):
        from finance.services import check_online_payment_with_gateway

        try:
            payment = Payment.objects.select_related('checkout').get(pk=pk)
        except (Payment.DoesNotExist, ValueError, DjangoValidationError):
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            result = check_online_payment_with_gateway(payment=payment, actor=request.user)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': str(exc)}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        except PaystackError as exc:
            return Response(
                {'detail': f'Could not reach Paystack: {exc.message}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        refreshed = _staff_payment_queryset().get(pk=payment.pk)
        return Response({**result, 'payment': PaymentSerializer(refreshed).data})


class MyPaymentCheckView(APIView):
    """
    POST /api/finance/my-payments/{id}/check/ — parent only.

    "Check payment status" on the parent's own pending (or failed) Paystack
    attempt: same check as staff "Check with Paystack", so a parent whose
    money left their account sees the invoice credited instead of paying
    again. Payments on other families' invoices are 404. Logged like the
    staff check, with the parent as actor.
    """

    permission_classes = [IsParent]
    throttle_classes = [GatewayCheckThrottle]

    def post(self, request, pk):
        from finance.services import check_online_payment_with_gateway

        qs = filter_queryset_for_parent_student_access(
            Payment.objects.select_related('checkout'),
            request.user,
            student_field='invoice__student_id',
        )
        try:
            payment = qs.get(pk=pk)
        except (Payment.DoesNotExist, ValueError, DjangoValidationError):
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            result = check_online_payment_with_gateway(payment=payment, actor=request.user)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': str(exc)}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)
        except PaystackError:
            return Response(
                {'detail': 'Could not reach Paystack right now. Try again in a few minutes.'},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        payment.refresh_from_db()
        return Response({**result, 'payment': ParentPaymentSerializer(payment).data})


class StaffPaymentReceiptView(APIView):
    """
    GET /api/finance/payments/{id}/receipt/ — admin or bursar.

    PDF receipt for a payment that has succeeded (reversed ones are
    stamped REVERSED). Pending and failed attempts have no receipt: 404.
    """

    permission_classes = [IsAdminOrBursar]
    throttle_classes = [ReceiptThrottle]

    def get(self, request, pk):
        from finance.receipts import receipt_payment_queryset

        try:
            payment = receipt_payment_queryset().get(pk=pk)
        except (Payment.DoesNotExist, ValueError, DjangoValidationError):
            return Response(
                {'detail': 'No receipt: this payment has not succeeded.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return _receipt_response(payment, request.user)


class MyPaymentReceiptView(APIView):
    """
    GET /api/finance/my-payments/{id}/receipt/ — parent only.

    Same PDF, for a payment on an invoice of a student linked to this
    parent. Anything else is 404 (no hint that the payment exists).
    """

    permission_classes = [IsParent]
    throttle_classes = [ReceiptThrottle]

    def get(self, request, pk):
        from finance.receipts import receipt_payment_queryset

        qs = filter_queryset_for_parent_student_access(
            receipt_payment_queryset(),
            request.user,
            student_field='invoice__student_id',
        )
        try:
            payment = qs.get(pk=pk)
        except (Payment.DoesNotExist, ValueError, DjangoValidationError):
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        return _receipt_response(payment, request.user)


class StaffPaymentDetailView(APIView):
    """GET /api/finance/payments/{id}/ — admin or bursar. Read-only."""

    permission_classes = [IsAdminOrBursar]

    def get(self, request, pk):
        try:
            payment = _staff_payment_queryset().get(pk=pk)
        except (Payment.DoesNotExist, ValueError, DjangoValidationError):
            return Response(
                {'detail': 'Not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(PaymentSerializer(payment).data)


def _money_as_api_string(value):
    from decimal import Decimal

    from rest_framework import serializers as drf_serializers

    field = drf_serializers.DecimalField(max_digits=12, decimal_places=2)
    if value is None:
        value = Decimal('0.00')
    return field.to_representation(value)


def _serialize_collection_bucket(bucket):
    return {
        'invoiced_total': _money_as_api_string(bucket['invoiced_total']),
        'collected_total': _money_as_api_string(bucket['collected_total']),
        'outstanding_total': _money_as_api_string(bucket['outstanding_total']),
        'overpaid_total': _money_as_api_string(bucket['overpaid_total']),
        'collection_rate': _money_as_api_string(bucket['collection_rate']),
        'invoice_count': bucket['invoice_count'],
        'paid_count': bucket['paid_count'],
        'partially_paid_count': bucket['partially_paid_count'],
        'unpaid_count': bucket['unpaid_count'],
    }


class CollectionDashboardView(APIView):
    """
    GET /api/finance/dashboard/collections/ — admin or bursar.

    Outstanding total and collection rate (collected vs invoiced) for the
    current term, broken down by class. Pass ``?term=<uuid>`` to pick a
    term; otherwise the school's active term is used.
    """

    permission_classes = [IsAdminOrBursar]

    def get(self, request):
        from academics.models import Term

        term_id = request.query_params.get('term')
        if term_id:
            try:
                term = Term.objects.select_related('session').get(pk=term_id)
            except (Term.DoesNotExist, ValueError, DjangoValidationError):
                return Response(
                    {'detail': 'Term not found.'},
                    status=status.HTTP_404_NOT_FOUND,
                )
        else:
            term = current_active_term()
            if term is None:
                return Response(
                    {
                        'detail': (
                            'No active term. Pass ?term=<id> or set an active term.'
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        data = collection_dashboard_for_term(term)
        overall = _serialize_collection_bucket(data['overall'])
        return Response(
            {
                'term': {
                    'id': str(term.id),
                    'name': term.name,
                    'session': term.session.name,
                    'is_active': term.is_active,
                },
                **overall,
                'by_class': [
                    {
                        'class_level_id': row['class_level_id'],
                        'class_level_name': row['class_level_name'],
                        **_serialize_collection_bucket(row),
                    }
                    for row in data['by_class']
                ],
                'overpaid_invoices': [
                    {
                        **row,
                        'total_amount': _money_as_api_string(row['total_amount']),
                        'amount_paid': _money_as_api_string(row['amount_paid']),
                        'overpaid_amount': _money_as_api_string(row['overpaid_amount']),
                    }
                    for row in data['overpaid_invoices']
                ],
            }
        )
