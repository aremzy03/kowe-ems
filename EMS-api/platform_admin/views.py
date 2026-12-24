from django_tenants.utils import get_public_schema_name
from rest_framework.response import Response
from rest_framework.views import APIView

from config.pagination import StandardPagination

from platform_admin.models import Tenant, WebhookLog
from platform_admin.permissions import IsPlatformAdmin
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers, status

from accounts.throttles import AuthUserThrottle
from platform_admin.services import (
    InvalidRevenuePeriod,
    change_tenant_address,
    cancel_tenant_deletion,
    delete_tenant,
    invite_tenant_admin,
    provision_tenant,
    revenue_overview,
    schedule_tenant_deletion,
    tenant_detail,
    tenant_root_domain,
    update_tenant,
)

# Recent deliveries only. The stored payload is already clipped at write time;
# the list returns a shorter preview so a default GET cannot dump raw bodies.
PAYLOAD_PREVIEW_LIMIT = 200
ERROR_MESSAGE_LIMIT = 280


def _money_as_api_string(value):
    from decimal import Decimal

    from rest_framework import serializers

    field = serializers.DecimalField(max_digits=12, decimal_places=2)
    if value is None:
        value = Decimal('0.00')
    return field.to_representation(value)


class PlatformRevenueOverviewView(APIView):
    """
    GET /api/platform/revenue/ — platform operator only (public host).

    Cross-tenant commission earned on Paystack fee payments, broken down
    by school. Optional ``from`` / ``to`` ISO dates (inclusive).
    """

    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        try:
            data = revenue_overview(
                from_raw=request.query_params.get('from') or '',
                to_raw=request.query_params.get('to') or '',
            )
        except InvalidRevenuePeriod as exc:
            return Response({'detail': str(exc)}, status=400)

        totals = data['totals']
        return Response(
            {
                'period': data['period'],
                'totals': {
                    'gross_amount': _money_as_api_string(totals['gross_amount']),
                    'commission_amount': _money_as_api_string(
                        totals['commission_amount']
                    ),
                    'net_to_school': _money_as_api_string(totals['net_to_school']),
                    'transaction_count': totals['transaction_count'],
                },
                'by_school': [
                    {
                        **row,
                        'gross_amount': _money_as_api_string(row['gross_amount']),
                        'commission_amount': _money_as_api_string(
                            row['commission_amount']
                        ),
                        'net_to_school': _money_as_api_string(row['net_to_school']),
                    }
                    for row in data['by_school']
                ],
            }
        )


def _clip(text, limit):
    text = text or ''
    if len(text) <= limit:
        return text
    return text[:limit]


def _primary_domain_name(tenant):
    domains = list(tenant.domains.all())
    if not domains:
        return None
    primary = next((domain for domain in domains if domain.is_primary), None)
    if primary is None:
        primary = min(domains, key=lambda domain: domain.domain)
    return primary.domain or None


def _tenant_slug(tenant, primary_domain):
    if primary_domain:
        return primary_domain.split('.')[0].lower()
    return tenant.schema_name.replace('_', '-')


def _tenant_row(tenant):
    primary_domain = _primary_domain_name(tenant)
    return {
        'id': str(tenant.id),
        'school_name': tenant.school_name,
        'schema_name': tenant.schema_name,
        'slug': _tenant_slug(tenant, primary_domain),
        'primary_domain': primary_domain,
        'is_active': tenant.is_active,
        'created_via': tenant.created_via,
        'created_at': tenant.created_at,
        'state': tenant.state,
        'deletion_due_on': tenant.deletion_due_on,
    }


def _validation_response(exc):
    detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': exc.messages}
    return Response(detail, status=status.HTTP_400_BAD_REQUEST)


class TenantProvisionSerializer(serializers.Serializer):
    school_name = serializers.CharField(max_length=255)
    slug = serializers.CharField(max_length=40)
    admin_email = serializers.EmailField()
    # Optional; one of NG_STATES (checked in create_school).
    state = serializers.CharField(max_length=40, required=False, allow_blank=True)


class TenantUpdateSerializer(serializers.Serializer):
    school_name = serializers.CharField(max_length=255, required=False)
    state = serializers.CharField(max_length=40, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class TenantAdminInviteSerializer(serializers.Serializer):
    email = serializers.EmailField()


class _StepUpSerializer(serializers.Serializer):
    confirm_slug = serializers.CharField(max_length=63)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    totp_code = serializers.CharField(required=False, allow_blank=True, max_length=8)


class TenantChangeAddressSerializer(_StepUpSerializer):
    new_slug = serializers.CharField(max_length=40)
    keep_old_address = serializers.BooleanField(default=True)


class TenantDeleteSerializer(_StepUpSerializer):
    pass


class TenantScheduleDeletionSerializer(_StepUpSerializer):
    due_on = serializers.DateField()


def _school_or_404(pk):
    return (
        Tenant.objects.exclude(schema_name=get_public_schema_name())
        .prefetch_related('domains')
        .filter(pk=pk)
        .first()
    )


class PlatformTenantListView(APIView):
    """
    GET  /api/platform/tenants/ — schools (public tenant omitted), paged,
         ``?search=`` on school name, slug or schema; ``?created_via=``
         ``platform`` or ``self_serve``. The body carries
         ``root_domain`` beside the page fields.
    POST /api/platform/tenants/ {school_name, slug, admin_email} — provision
         a school: schema + tenant migrations, primary domain
         ``{slug}.{TENANT_ROOT_DOMAIN}``, and an emailed invite for the first
         admin. Takes a few seconds (migrations run inline).
    """

    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        from django.db.models import Q

        tenants = (
            Tenant.objects.exclude(schema_name=get_public_schema_name())
            .prefetch_related('domains')
            .order_by('school_name', 'schema_name', 'id')
        )
        search = (request.query_params.get('search') or '').strip()
        if search:
            tenants = tenants.filter(
                Q(school_name__icontains=search)
                | Q(schema_name__icontains=search)
                | Q(domains__domain__icontains=search)
            ).distinct()
        created_via = (request.query_params.get('created_via') or '').strip()
        if created_via:
            if created_via not in Tenant.CreatedVia.values:
                return Response(
                    {'created_via': f'Choose one of: {", ".join(Tenant.CreatedVia.values)}.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            tenants = tenants.filter(created_via=created_via)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(tenants, request, view=self)
        response = paginator.get_paginated_response([_tenant_row(t) for t in page])
        response.data['root_domain'] = tenant_root_domain()
        return response

    def post(self, request):
        serializer = TenantProvisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            tenant, invite_sent = provision_tenant(
                invited_by=request.user, **serializer.validated_data,
            )
        except DjangoValidationError as exc:
            return _validation_response(exc)
        tenant = _school_or_404(tenant.pk)
        return Response(
            {**_tenant_row(tenant), 'invite_sent': invite_sent},
            status=status.HTTP_201_CREATED,
        )


class PlatformTenantDetailView(APIView):
    """
    GET   /api/platform/tenants/{id}/ — school row plus members, admins,
          pending admin invites, settlement account, revenue, last webhook.
    PATCH /api/platform/tenants/{id}/ {school_name?, state?, is_active?}. Turning a
          school inactive locks every user out and stops webhook routing to it.
    """

    permission_classes = [IsPlatformAdmin]

    def get(self, request, pk):
        tenant = _school_or_404(pk)
        if tenant is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response({**_tenant_row(tenant), **tenant_detail(tenant)})

    def patch(self, request, pk):
        tenant = _school_or_404(pk)
        if tenant is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = TenantUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            update_tenant(tenant, actor=request.user, **serializer.validated_data)
        except DjangoValidationError as exc:
            return _validation_response(exc)
        tenant = _school_or_404(pk)
        return Response({**_tenant_row(tenant), **tenant_detail(tenant)})


class PlatformTenantAdminInviteView(APIView):
    """
    POST /api/platform/tenants/{id}/admin-invites/ {email}

    Email a school-admin invite, e.g. when a school has lost its admin.
    Replaces any pending invite for the same email.
    """

    permission_classes = [IsPlatformAdmin]

    def post(self, request, pk):
        tenant = _school_or_404(pk)
        if tenant is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = TenantAdminInviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            invite, sent = invite_tenant_admin(
                tenant, email=serializer.validated_data['email'], invited_by=request.user,
            )
        except DjangoValidationError as exc:
            return _validation_response(exc)
        return Response(
            {
                'email': invite.email,
                'expires_at': invite.expires_at,
                'invite_sent': sent,
            },
            status=status.HTTP_201_CREATED,
        )


class PlatformTenantChangeAddressView(APIView):
    """
    POST /api/platform/tenants/{id}/change-address/
    {new_slug, confirm_slug, password, totp_code?, keep_old_address=true}

    ``confirm_slug`` must be the current address; ``password`` (and
    ``totp_code`` when the operator has 2FA) re-verifies the operator.
    """

    permission_classes = [IsPlatformAdmin]
    throttle_classes = [AuthUserThrottle]

    def post(self, request, pk):
        tenant = _school_or_404(pk)
        if tenant is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = TenantChangeAddressSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            change_tenant_address(tenant, actor=request.user, **serializer.validated_data)
        except DjangoValidationError as exc:
            return _validation_response(exc)
        tenant = _school_or_404(pk)
        return Response({**_tenant_row(tenant), **tenant_detail(tenant)})


class PlatformTenantDeleteView(APIView):
    """
    POST /api/platform/tenants/{id}/delete/ {confirm_slug, password, totp_code?}

    Permanently deletes an inactive school, its schema and files, now.
    Re-verifies the operator like change-address.
    """

    permission_classes = [IsPlatformAdmin]
    throttle_classes = [AuthUserThrottle]

    def post(self, request, pk):
        tenant = _school_or_404(pk)
        if tenant is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = TenantDeleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            snapshot = delete_tenant(tenant, actor=request.user, **serializer.validated_data)
        except DjangoValidationError as exc:
            return _validation_response(exc)
        return Response({'detail': 'School deleted.', **snapshot})


class PlatformTenantScheduleDeletionView(APIView):
    """
    /api/platform/tenants/{id}/scheduled-deletion/

    POST {due_on, confirm_slug, password, totp_code?}: the school is leaving;
    delete it on that day. It keeps working until then.
    DELETE: cancel it.
    """

    permission_classes = [IsPlatformAdmin]
    throttle_classes = [AuthUserThrottle]

    def post(self, request, pk):
        tenant = _school_or_404(pk)
        if tenant is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = TenantScheduleDeletionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            schedule_tenant_deletion(tenant, actor=request.user, **serializer.validated_data)
        except DjangoValidationError as exc:
            return _validation_response(exc)
        return Response({**_tenant_row(tenant), **tenant_detail(tenant)})

    def delete(self, request, pk):
        tenant = _school_or_404(pk)
        if tenant is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        cancel_tenant_deletion(tenant, actor=request.user)
        return Response({**_tenant_row(tenant), **tenant_detail(tenant)})


class PlatformWebhookLogListView(APIView):
    """
    GET /api/platform/webhooks/ — platform operator only (public schema).

    ``WebhookLog`` rows, newest first, paged. ``payload_preview`` and
    ``error_message`` are truncated. This does not replay a delivery.
    """

    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        rows = (
            WebhookLog.objects.select_related('tenant')
            .order_by('-received_at', '-id')
        )
        paginator = StandardPagination()
        rows = paginator.paginate_queryset(rows, request, view=self)
        results = [
            {
                'id': str(row.id),
                'received_at': row.received_at,
                'signature_valid': row.signature_valid,
                'event': row.event,
                'reference': row.reference,
                'subaccount_code': row.subaccount_code,
                'school_name': row.tenant.school_name if row.tenant_id else None,
                'outcome': row.outcome,
                'error_message': _clip(row.error_message, ERROR_MESSAGE_LIMIT),
                'payload_preview': _clip(row.payload, PAYLOAD_PREVIEW_LIMIT),
            }
            for row in rows
        ]
        return paginator.get_paginated_response(results)


# ---------------------------------------------------------------------------
# Settlement account approval (audit C-2)
# ---------------------------------------------------------------------------


def _school_tenant_or_none(schema_name):
    from django_tenants.utils import schema_exists

    tenant = (
        Tenant.objects.exclude(schema_name=get_public_schema_name())
        .filter(schema_name=schema_name)
        .first()
    )
    if tenant is None or not schema_exists(tenant.schema_name):
        return None
    return tenant


def _account_row(tenant, account, replaces=None):
    """``replaces``: the active account a pending one takes over from."""
    return {
        'schema_name': tenant.schema_name,
        'school_name': tenant.school_name,
        'id': str(account.id),
        'subaccount_code': account.subaccount_code,
        'bank_name': account.bank_name,
        'account_number': account.masked_account_number,
        'account_name': account.account_name,
        'approval_status': account.approval_status,
        'submitted_by': account.created_by.email if account.created_by_id else None,
        'created_at': account.created_at,
        'approved_at': account.approved_at,
        'change_requested_at': account.change_requested_at,
        'change_request_note': account.change_request_note,
        'change_released_at': account.change_released_at,
        'change_requested_by': (
            account.change_requested_by.email if account.change_requested_by_id else None
        ),
        'replaces': (
            {
                'bank_name': replaces.bank_name,
                'account_number': replaces.masked_account_number,
                'account_name': replaces.account_name,
            }
            if replaces is not None
            else None
        ),
    }


class PlatformPaymentAccountListView(APIView):
    """
    GET /api/platform/payment-accounts/?status=pending_approval|approved
        &change_requested=true

    Settlement accounts across schools, paged (the list is assembled across
    school schemas, then sliced). Compare ``account_name`` (from the
    bank) with ``school_name`` before approving.
    """

    permission_classes = [IsPlatformAdmin]

    def get(self, request):
        from django_tenants.utils import schema_context, schema_exists

        from finance.models import SchoolPaymentAccount

        wanted = (request.query_params.get('status') or '').strip()
        if wanted and wanted not in ('pending_approval', 'approved'):
            return Response({'detail': 'Invalid status.'}, status=400)
        change_requested = (request.query_params.get('change_requested') or '').strip().lower()
        if change_requested and change_requested not in ('true', 'false'):
            return Response({'detail': 'change_requested must be true or false.'}, status=400)
        results = []
        tenants = Tenant.objects.exclude(
            schema_name=get_public_schema_name()
        ).order_by('school_name')
        for tenant in tenants:
            if not schema_exists(tenant.schema_name):
                continue
            with schema_context(tenant.schema_name):
                accounts = list(
                    SchoolPaymentAccount.objects.select_related(
                        'created_by', 'change_requested_by',
                    )
                )
                active = next((a for a in accounts if a.is_active), None)
                for account in accounts:
                    row = _account_row(
                        tenant, account, replaces=None if account.is_active else active,
                    )
                    if wanted and row['approval_status'] != wanted:
                        continue
                    if change_requested and (
                        bool(row['change_requested_at']) != (change_requested == 'true')
                    ):
                        continue
                    results.append(row)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(results, request, view=self)
        return paginator.get_paginated_response(page)


class PlatformPaymentAccountApproveView(APIView):
    """POST /api/platform/payment-accounts/<schema_name>/approve/"""

    permission_classes = [IsPlatformAdmin]

    def post(self, request, schema_name):
        from django_tenants.utils import tenant_context

        from finance.services import (
            PaymentAccountNotPending,
            approve_school_payment_account,
        )

        tenant = _school_tenant_or_none(schema_name)
        if tenant is None:
            return Response({'detail': 'Unknown school.'}, status=404)
        with tenant_context(tenant):
            try:
                account = approve_school_payment_account(approved_by=request.user)
            except PaymentAccountNotPending as exc:
                return Response({'detail': str(exc)}, status=409)
            row = _account_row(tenant, account)
        return Response(row)


class PlatformPaymentAccountRejectView(APIView):
    """POST /api/platform/payment-accounts/<schema_name>/reject/  {reason}"""

    permission_classes = [IsPlatformAdmin]

    def post(self, request, schema_name):
        from django_tenants.utils import tenant_context

        from finance.services import (
            PaymentAccountNotPending,
            reject_school_payment_account,
        )

        reason = str(request.data.get('reason') or '').strip()
        if not reason:
            return Response({'reason': ['Give a reason.']}, status=400)
        tenant = _school_tenant_or_none(schema_name)
        if tenant is None:
            return Response({'detail': 'Unknown school.'}, status=404)
        with tenant_context(tenant):
            try:
                reject_school_payment_account(rejected_by=request.user, reason=reason)
            except PaymentAccountNotPending as exc:
                return Response({'detail': str(exc)}, status=409)
        return Response({'detail': 'Settlement account rejected.'})



class PlatformPaymentAccountReleaseView(APIView):
    """
    POST /api/platform/payment-accounts/<schema_name>/release/

    The school asked to change its approved account. Lets it submit new
    details; the current account keeps taking payments until they are
    approved.
    """

    permission_classes = [IsPlatformAdmin]

    def post(self, request, schema_name):
        from django_tenants.utils import tenant_context

        from finance.services import (
            PaymentAccountChangeError,
            release_payment_account_for_change,
        )

        tenant = _school_tenant_or_none(schema_name)
        if tenant is None:
            return Response({'detail': 'Unknown school.'}, status=404)
        with tenant_context(tenant):
            try:
                release_payment_account_for_change(released_by=request.user)
            except PaymentAccountChangeError as exc:
                return Response({'detail': str(exc)}, status=409)
        return Response({'detail': 'Released. The school can add new details; the current account stays on until you approve them.'})
