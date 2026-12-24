"""Staff directory, invite inbox, invite accept, and parent self-signup."""

from django.contrib.auth import get_user_model

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from django.db.models import Exists, OuterRef
from django_otp.plugins.otp_totp.models import TOTPDevice
from rest_framework.decorators import action

from config import analytics
from config.search import search_q
from accounts.passwords import revoke_refresh_tokens
from accounts.session import attach_refresh_cookie, signup_session
from accounts.throttles import AuthEmailThrottle, AuthEndpointThrottle
from memberships.audit import log_membership_action
from memberships.emails import (
    send_parent_signup_confirm_email,
    send_parent_signup_existing_member_email,
    send_staff_invite_email,
)
from memberships.models import MembershipAuditLog, SchoolMembership, StaffInvite
from memberships.permissions import IsSchoolAdmin
from memberships.serializers import (
    LAST_ADMIN_MESSAGE,
    ParentSignupConfirmSerializer,
    ParentSignupSerializer,
    SchoolMembershipSerializer,
    StaffInviteAcceptSerializer,
    StaffInviteCreateSerializer,
    StaffInviteSerializer,
    make_parent_signup_token,
    would_remove_last_active_admin,
)

User = get_user_model()


def _query_bool(value):
    """Parse a query-string flag. None if the value is not a recognised bool."""
    if value is None:
        return None
    lowered = str(value).strip().lower()
    if lowered in ('1', 'true', 'yes'):
        return True
    if lowered in ('0', 'false', 'no'):
        return False
    return None


class SchoolMembershipViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    Tenant-scoped staff directory.

    List / retrieve / PATCH ``role`` and ``is_active``. Create stays on
    invite-accept and parent signup — POST is not allowed here.

    Destroy is a **soft deactivate** (``is_active=false``). PATCH
    ``is_active=false`` does the same thing. ``delete-account`` then removes
    the person for good.

    Default list is staff roles (admin / teacher / bursar). Parents are
    omitted unless ``?role=parent`` (or another explicit ``?role=``).
    """

    serializer_class = SchoolMembershipSerializer
    permission_classes = [IsSchoolAdmin]
    # POST only reaches reset-2fa and delete-account; there is no create.
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']
    lookup_value_regex = r'[0-9a-f-]{36}'
    queryset = SchoolMembership.objects.select_related('user').all()

    def get_queryset(self):
        qs = SchoolMembership.objects.select_related('user').annotate(
            has_two_factor=Exists(
                TOTPDevice.objects.filter(user_id=OuterRef('user_id'), confirmed=True)
            )
        )
        role = self.request.query_params.get('role')
        if role:
            if role not in SchoolMembership.Role.values:
                return qs.none()
            qs = qs.filter(role=role)
        elif self.action == 'list':
            qs = qs.filter(role__in=SchoolMembership.STAFF_ROLES)

        is_active = _query_bool(self.request.query_params.get('is_active'))
        if is_active is not None:
            qs = qs.filter(is_active=is_active)

        search = (self.request.query_params.get('search') or '').strip()
        if search and self.action == 'list':
            qs = qs.filter(
                search_q(search, 'user__first_name', 'user__last_name', 'user__email')
            )
        return qs

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        before_role, before_active = instance.role, instance.is_active
        response = super().update(request, *args, **kwargs)
        instance.refresh_from_db()
        if instance.role != before_role:
            log_membership_action(
                MembershipAuditLog.Action.ROLE_CHANGED,
                actor=request.user,
                membership=instance,
                details={'before': before_role, 'after': instance.role},
            )
        if instance.is_active != before_active:
            log_membership_action(
                MembershipAuditLog.Action.REACTIVATED
                if instance.is_active
                else MembershipAuditLog.Action.DEACTIVATED,
                actor=request.user,
                membership=instance,
                details={'role': instance.role},
            )
        return response

    @action(detail=True, methods=['post'], url_path='reset-2fa')
    def reset_two_factor(self, request, pk=None):
        """
        POST /api/memberships/members/{id}/reset-2fa/

        Admin only. Deletes the member's authenticator devices so they set
        up two-factor again at next sign-in, and signs them out everywhere.
        Admins cannot reset their own (they re-enrol from their profile).
        Devices live on the shared User, so this applies at every school
        the person belongs to.
        """
        membership = self.get_object()
        if membership.user_id == request.user.pk:
            return Response(
                {
                    'detail': (
                        'You cannot reset your own two-factor sign-in here. '
                        'Use "Set up again" on your profile, or ask another admin.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if membership.role == SchoolMembership.Role.PARENT:
            return Response(
                {'detail': 'Two-factor reset is only for staff accounts.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        deleted, _ = TOTPDevice.objects.filter(user_id=membership.user_id).delete()
        revoke_refresh_tokens(membership.user)
        log_membership_action(
            MembershipAuditLog.Action.TWO_FACTOR_RESET,
            actor=request.user,
            membership=membership,
            details={'devices_removed': deleted, 'role': membership.role},
        )
        return Response(
            {
                'detail': (
                    'Two-factor sign-in was reset. They will set it up again '
                    'the next time they sign in.'
                ),
                'devices_removed': deleted,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], url_path='delete-account')
    def delete_account(self, request, pk=None):
        """
        POST /api/memberships/members/{id}/delete-account/

        Admin only. Deletes a staff member whose access was already removed,
        and their account if no other school uses it. Staff can't do this
        themselves (accounts/erasure.py).
        """
        from accounts.erasure import delete_staff_member
        from accounts.passwords import send_account_deleted_email

        membership = self.get_object()
        problem = None
        if membership.role == SchoolMembership.Role.PARENT:
            problem = 'Only staff can be deleted here.'
        elif membership.is_active:
            # Also keeps the last admin safe: they can't be deactivated.
            problem = 'Deactivate this person first.'
        if problem:
            return Response({'detail': problem}, status=status.HTTP_400_BAD_REQUEST)
        email = membership.user.email
        erased = delete_staff_member(membership, actor=request.user)
        if erased:
            tenant = getattr(request, 'tenant', None)
            send_account_deleted_email(
                email, by_school=getattr(tenant, 'school_name', None) or connection.schema_name,
            )
        return Response({'account_deleted': erased})

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if would_remove_last_active_admin(instance, new_is_active=False):
            return Response(
                {'detail': LAST_ADMIN_MESSAGE},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if instance.is_active:
            instance.is_active = False
            instance.save(update_fields=['is_active'])
            log_membership_action(
                MembershipAuditLog.Action.DEACTIVATED,
                actor=request.user,
                membership=instance,
                details={'role': instance.role},
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class StaffInviteViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    Staff invite inbox + create.

    POST /api/memberships/invites/ — school-admin only; emails the accept
    link. Token is never returned (see StaffInviteSerializer).

    GET list defaults to pending invites. ``?status=`` selects another
    status. Tokens are never included.

    DELETE revokes a pending invite by setting status=expired (same
    sentinel used when a newer invite supersedes an older pending one).
    """

    serializer_class = StaffInviteSerializer
    permission_classes = [IsSchoolAdmin]
    http_method_names = ['get', 'post', 'delete', 'head', 'options']
    lookup_value_regex = r'[0-9a-f-]{36}'
    queryset = StaffInvite.objects.all()

    def get_queryset(self):
        qs = StaffInvite.objects.all()
        if self.action != 'list':
            return qs

        stale = qs.filter(
            status=StaffInvite.Status.PENDING,
            expires_at__lte=timezone.now(),
        )
        if stale.exists():
            stale.update(status=StaffInvite.Status.EXPIRED)

        search = (self.request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(search_q(search, 'email', 'first_name', 'last_name'))

        status_filter = self.request.query_params.get('status')
        if status_filter:
            if status_filter not in StaffInvite.Status.values:
                return qs.none()
            return qs.filter(status=status_filter)
        return qs.filter(status=StaffInvite.Status.PENDING)

    def create(self, request, *args, **kwargs):
        serializer = StaffInviteCreateSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        invite = serializer.save()

        tenant = getattr(request, 'tenant', None)
        school_name = getattr(tenant, 'school_name', None) or connection.schema_name
        accept_url = send_staff_invite_email(
            request=request,
            invite=invite,
            school_name=school_name,
        )

        log_membership_action(
            MembershipAuditLog.Action.INVITE_SENT,
            actor=request.user,
            email=invite.email,
            details={'role': invite.role, 'invite_id': str(invite.pk)},
        )
        data = StaffInviteSerializer(invite).data
        # The URL carries the single-use token. Only the invitee's inbox may
        # see it, so the inviting admin gets it in DEBUG only (audit M-1).
        if settings.DEBUG:
            data['accept_url'] = accept_url
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def resend(self, request, pk=None):
        """Email a pending invite again with a fresh expiry; its classes are kept."""
        from memberships.models import _default_invite_expires_at

        invite = self.get_object()
        if invite.status == StaffInvite.Status.ACCEPTED:
            return Response(
                {'detail': 'This invitation has already been accepted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if invite.status == StaffInvite.Status.EXPIRED and StaffInvite.objects.filter(
            email__iexact=invite.email, status=StaffInvite.Status.PENDING,
        ).exclude(pk=invite.pk).exists():
            return Response(
                {'detail': 'A newer invitation for this email is pending. Resend that one.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        invite.status = StaffInvite.Status.PENDING
        invite.expires_at = _default_invite_expires_at()
        invite.save(update_fields=['status', 'expires_at'])
        tenant = getattr(request, 'tenant', None)
        school_name = getattr(tenant, 'school_name', None) or connection.schema_name
        accept_url = send_staff_invite_email(request=request, invite=invite, school_name=school_name)
        log_membership_action(
            MembershipAuditLog.Action.INVITE_SENT,
            actor=request.user,
            email=invite.email,
            details={'role': invite.role, 'invite_id': str(invite.pk), 'source': 'resend'},
        )
        data = StaffInviteSerializer(invite).data
        if settings.DEBUG:
            data['accept_url'] = accept_url
        return Response(data)

    def destroy(self, request, *args, **kwargs):
        invite = self.get_object()
        invite.mark_expired_if_needed()
        if invite.status != StaffInvite.Status.PENDING:
            return Response(
                {'detail': 'Only pending invitations can be revoked.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        invite.status = StaffInvite.Status.EXPIRED
        invite.save(update_fields=['status'])
        log_membership_action(
            MembershipAuditLog.Action.INVITE_REVOKED,
            actor=request.user,
            email=invite.email,
            details={'role': invite.role, 'invite_id': str(invite.pk)},
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class StaffImportView(APIView):
    """
    Bulk staff import — school admin.

    GET   the CSV template.
    POST  ``file`` (CSV/.xlsx) or ``text`` (rows pasted from a spreadsheet),
          ``dry_run`` (default true), ``skip_invalid`` (default false).
          The preview checks every row; applying invites new people (each
          gets their own single-use link) and gives existing teachers their
          classes for the current term. Rules in memberships/staff_import.py.
    """

    permission_classes = [IsSchoolAdmin]

    def get(self, request):
        from django.http import HttpResponse

        from memberships.staff_import import template_csv

        response = HttpResponse(template_csv(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="kowe-staff-template.csv"'
        return response

    def post(self, request):
        from django.core.exceptions import ValidationError as DjangoValidationError

        from memberships.staff_import import import_staff

        upload = request.FILES.get('file')
        text = (request.data.get('text') or '').strip()
        if upload is not None:
            data, file_name = upload.read(), getattr(upload, 'name', '')
        elif text:
            data, file_name = text.encode('utf-8'), ''
        else:
            return Response(
                {'file': ['Choose a CSV or Excel (.xlsx) file, or paste the rows.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        def flag(name, default):
            raw = str(request.data.get(name, '')).strip().lower()
            return default if raw == '' else raw in ('1', 'true', 'yes', 'on')

        try:
            result = import_staff(
                data=data,
                actor=request.user,
                dry_run=flag('dry_run', True),
                skip_invalid=flag('skip_invalid', False),
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else {'detail': exc.messages}
            return Response(detail, status=status.HTTP_400_BAD_REQUEST)

        invites = result.pop('_invites', [])
        if result['applied']:
            tenant = getattr(request, 'tenant', None)
            school_name = getattr(tenant, 'school_name', None) or connection.schema_name
            for invite in invites:
                # One bad address must not stop the rest. A failed email is
                # reported, and the invite can be sent again from the Staff page.
                try:
                    accept_url = send_staff_invite_email(request=request, invite=invite, school_name=school_name)
                except Exception:  # noqa: BLE001 — any mail backend error
                    result['email_failures'].append(invite.email)
                    accept_url = None
                log_membership_action(
                    MembershipAuditLog.Action.INVITE_SENT,
                    actor=request.user,
                    email=invite.email,
                    details={'role': invite.role, 'invite_id': str(invite.pk), 'source': 'import'},
                )
                entry = {'email': invite.email, 'id': str(invite.pk)}
                # Same rule as a single invite: the link is the invitee's alone (audit M-1).
                if settings.DEBUG and accept_url:
                    entry['accept_url'] = accept_url
                result['invites'].append(entry)
            log_membership_action(
                MembershipAuditLog.Action.STAFF_IMPORTED,
                actor=request.user,
                details={
                    'file_name': file_name,
                    'invited': result['totals']['invite'],
                    'assigned': result['totals']['assign'],
                    'skipped_rows': result['totals']['errors'],
                },
            )
        return Response(result)


class StaffInviteAcceptView(APIView):
    """
    POST /api/memberships/invites/accept/

    Public. Body: token, and password (+ optional names) when the invitee
    does not already have a shared User. Creates SchoolMembership and marks
    the invite accepted. Clear 400s for expired / already-used tokens.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthEndpointThrottle]

    def post(self, request, *args, **kwargs):
        serializer = StaffInviteAcceptSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        result = serializer.save()
        membership = result['membership']
        user = result['user']
        analytics.capture_actor_on_commit(
            'staff_invite_accepted', actor=user, role=membership.role,
        )
        # The serializer checked a password either way (the new one, or an
        # existing account's current one), so sign the invitee straight in.
        session, refresh = signup_session(request, user)
        response = Response(
            {
                'detail': 'Invitation accepted.',
                'session': session,
                'created_user': result['created_user'],
                'membership': {
                    'id': str(membership.id),
                    'role': membership.role,
                    'is_active': membership.is_active,
                },
                'user': {
                    'id': str(user.id),
                    'email': user.email,
                    'first_name': user.first_name,
                    'last_name': user.last_name,
                },
            },
            status=status.HTTP_200_OK,
        )
        return attach_refresh_cookie(response, refresh)


_SIGNUP_SENT_DETAIL = (
    'Check your email for a link to finish creating your parent account.'
)


class ParentSignupView(APIView):
    """
    POST /api/memberships/parents/signup/  {email, first_name?, last_name?, codes?}

    ``codes`` (from an invite link) ride in the signed token and are
    redeemed on confirm; an existing member gets a login link carrying them.

    Public, throttled. Emails a confirmation link and returns 202 with the
    same body whether or not the email already has an account, so the
    endpoint neither creates unverified accounts nor reveals which emails
    exist (audit C-1 / H-3). Finish with ``parents/signup/confirm/``.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthEndpointThrottle, AuthEmailThrottle]

    def post(self, request, *args, **kwargs):
        serializer = ParentSignupSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        email = data['email']
        tenant = getattr(request, 'tenant', None)
        school_name = getattr(tenant, 'school_name', None) or connection.schema_name

        body = {'detail': _SIGNUP_SENT_DETAIL}
        existing = User.objects.filter(email__iexact=email).first()
        if existing is not None and SchoolMembership.objects.filter(
            user=existing
        ).exists():
            send_parent_signup_existing_member_email(
                request=request, email=existing.email, school_name=school_name,
                codes=data.get('codes') or [],
            )
        elif existing is None or existing.is_active:
            token = make_parent_signup_token(
                email=existing.email if existing is not None else email,
                schema_name=connection.schema_name,
                first_name=data.get('first_name') or '',
                last_name=data.get('last_name') or '',
                codes=data.get('codes') or [],
            )
            confirm_url = send_parent_signup_confirm_email(
                request=request,
                email=existing.email if existing is not None else email,
                token=token,
                school_name=school_name,
            )
            # Local convenience for Bruno / console email, like accept_url.
            # Never in production: it would reveal which emails exist.
            if settings.DEBUG:
                body['confirm_url'] = confirm_url
        return Response(body, status=status.HTTP_202_ACCEPTED)


class ParentSignupConfirmView(APIView):
    """
    POST /api/memberships/parents/signup/confirm/
    {token, password?, first_name?, last_name?}

    Public, throttled. ``password`` is required when the email has no
    account yet. Creates the parent membership for this school, then
    redeems any linking codes in the token. A bad code does not stop the
    signup: it is listed in ``not_linked``.
    """

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [AuthEndpointThrottle]

    def post(self, request, *args, **kwargs):
        serializer = ParentSignupConfirmSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        result = serializer.save()
        membership = result['membership']
        user = result['user']
        analytics.capture_actor_on_commit(
            'parent_signed_up',
            actor=user,
            role=membership.role,
            properties={'linked_count': len(result['linked'])},
        )
        # Only a brand-new account chose a password here. An existing
        # account was attached from the emailed link alone, so it signs in
        # with its own password rather than getting a session from the link.
        session, refresh = (
            signup_session(request, user) if result['created_user'] else (None, None)
        )
        response = Response(
            {
                'detail': 'Parent account created.',
                'session': session,
                'created_user': result['created_user'],
                'linked': result['linked'],
                'not_linked': result['not_linked'],
                'membership': {
                    'id': str(membership.id),
                    'role': membership.role,
                    'is_active': membership.is_active,
                },
                'user': {
                    'id': str(user.id),
                    'email': user.email,
                    'first_name': user.first_name,
                    'last_name': user.last_name,
                },
            },
            status=status.HTTP_201_CREATED,
        )
        return attach_refresh_cookie(response, refresh)
