"""Serializers for staff invite create / accept and parent self-signup."""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import connection, transaction
from django.utils import timezone
from django_tenants.utils import get_public_schema_name
from rest_framework import serializers
from rest_framework.exceptions import Throttled

from accounts.lockout import is_locked_out, record_failure
from memberships.models import SchoolMembership, StaffInvite

User = get_user_model()

LAST_ADMIN_MESSAGE = 'Cannot remove the last active school admin.'


def would_remove_last_active_admin(membership, *, new_role=None, new_is_active=None):
    """True when this change would leave the school with no active admin."""
    if membership.role != SchoolMembership.Role.ADMIN or not membership.is_active:
        return False
    role = membership.role if new_role is None else new_role
    is_active = membership.is_active if new_is_active is None else new_is_active
    if role == SchoolMembership.Role.ADMIN and is_active:
        return False
    # Lock the active admin rows so two concurrent demotions cannot both
    # see "another admin exists" and leave the school with none (audit L-7).
    # Callers run inside transaction.atomic.
    other_admins = list(
        SchoolMembership.objects.select_for_update()
        .filter(role=SchoolMembership.Role.ADMIN, is_active=True)
        .exclude(pk=membership.pk)
        .values_list('pk', flat=True)
    )
    return not other_admins


class SchoolMembershipSerializer(serializers.ModelSerializer):
    """
    Staff directory row. ``user`` is the shared User PK (UUID) used by
    assignment ViewSets. Create is invite/signup only — this serializer
    is list/retrieve/PATCH.
    """

    email = serializers.EmailField(source='user.email', read_only=True)
    # Writable only to fill in a missing name (see validate). The name lives
    # on the shared User, so changing a name someone already set is left to
    # them (PATCH /api/auth/me/), not to one school's admin.
    first_name = serializers.CharField(
        source='user.first_name', required=False, allow_blank=True, max_length=150,
    )
    last_name = serializers.CharField(
        source='user.last_name', required=False, allow_blank=True, max_length=150,
    )

    # Annotated on the viewset queryset (confirmed TOTP device on the user).
    has_two_factor = serializers.BooleanField(read_only=True, default=False)

    class Meta:
        model = SchoolMembership
        fields = (
            'id',
            'user',
            'email',
            'first_name',
            'last_name',
            'role',
            'is_active',
            'joined_at',
            'has_two_factor',
        )
        read_only_fields = (
            'id',
            'user',
            'email',
            'joined_at',
            'has_two_factor',
        )

    def validate(self, attrs):
        names = attrs.get('user') or {}
        if names and self.instance is not None:
            user = self.instance.user
            for field in ('first_name', 'last_name'):
                if field not in names:
                    continue
                names[field] = (names[field] or '').strip()
                current = (getattr(user, field) or '').strip()
                if current and names[field] != current:
                    raise serializers.ValidationError(
                        {
                            field: (
                                'This person has already set their name. They can '
                                'change it from their own profile.'
                            )
                        }
                    )
        if self.instance is not None and 'role' in attrs:
            parent = SchoolMembership.Role.PARENT
            if (self.instance.role == parent) != (attrs['role'] == parent):
                raise serializers.ValidationError(
                    {
                        'role': (
                            'Parent and staff accounts are onboarded differently. '
                            'Send a staff invite instead of changing this role.'
                        )
                    }
                )
        if self.instance is not None and would_remove_last_active_admin(
            self.instance,
            new_role=attrs.get('role'),
            new_is_active=attrs.get('is_active'),
        ):
            raise serializers.ValidationError(LAST_ADMIN_MESSAGE)
        return attrs

    def update(self, instance, validated_data):
        names = validated_data.pop('user', None)
        instance = super().update(instance, validated_data)
        _apply_name_fill(instance, names)
        return instance


def _apply_name_fill(membership, names):
    """Write filled-in names to the shared User (validated as blanks only)."""
    if not names:
        return
    user = membership.user
    fields = []
    for field in ('first_name', 'last_name'):
        if names.get(field):
            setattr(user, field, names[field])
            fields.append(field)
    if fields:
        user.save(update_fields=fields)


class StaffInviteCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=StaffInvite.Role.choices)

    def validate_email(self, value):
        return User.objects.normalize_email(value)

    def validate(self, attrs):
        email = attrs['email']
        if SchoolMembership.objects.filter(user__email__iexact=email, is_active=True).exists():
            raise serializers.ValidationError(
                {'email': 'This email already has an active membership at this school.'}
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        request = self.context['request']
        # Supersede any earlier pending invite for the same email in this tenant.
        StaffInvite.objects.filter(
            email__iexact=validated_data['email'],
            status=StaffInvite.Status.PENDING,
        ).update(status=StaffInvite.Status.EXPIRED)

        return StaffInvite.objects.create(
            email=validated_data['email'],
            role=validated_data['role'],
            invited_by=request.user,
        )


class StaffInviteSerializer(serializers.ModelSerializer):
    """Response shape after creating an invite (token is not returned to clients)."""

    class Meta:
        model = StaffInvite
        fields = (
            'id', 'email', 'role', 'status', 'expires_at', 'created_at',
            'first_name', 'last_name', 'classes',
        )
        read_only_fields = fields

    classes = serializers.SerializerMethodField()

    def get_classes(self, invite):
        """What a pending teacher invite will assign, e.g. ["Form teacher of JSS1 A", "Mathematics in JSS1 B"]."""
        from memberships.staff_import import describe_pending_assignments

        return describe_pending_assignments(invite)


class StaffInviteAcceptSerializer(serializers.Serializer):
    token = serializers.CharField()
    password = serializers.CharField(write_only=True, required=False, allow_blank=False)
    first_name = serializers.CharField(required=False, allow_blank=True, default='')
    last_name = serializers.CharField(required=False, allow_blank=True, default='')

    def validate(self, attrs):
        token = attrs['token']
        try:
            invite = StaffInvite.objects.get(token=token)
        except StaffInvite.DoesNotExist:
            raise serializers.ValidationError(
                {'token': 'Invalid invitation token.'}
            )

        invite.mark_expired_if_needed()

        if invite.status == StaffInvite.Status.ACCEPTED:
            raise serializers.ValidationError(
                {'token': 'This invitation has already been used.'}
            )
        if invite.status == StaffInvite.Status.EXPIRED or invite.is_expired():
            if invite.status != StaffInvite.Status.EXPIRED:
                invite.status = StaffInvite.Status.EXPIRED
                invite.save(update_fields=['status'])
            raise serializers.ValidationError(
                {'token': 'This invitation has expired.'}
            )
        if invite.status != StaffInvite.Status.PENDING:
            raise serializers.ValidationError(
                {'token': 'This invitation is no longer valid.'}
            )

        user = User.objects.filter(email__iexact=invite.email).first()
        if user is None:
            password = attrs.get('password')
            if not password:
                raise serializers.ValidationError(
                    {
                        'password': (
                            'Password is required to create an account for this email.'
                        )
                    }
                )
            validate_password(password, user=User(email=invite.email))
        else:
            # The account already exists. The token proves access to the
            # inbox, but staff roles also require the account's password, so
            # an invite cannot hand a role to whoever controls the account
            # under a different password (audit C-1).
            password = attrs.get('password')
            # Wrong guesses count toward the account's login lockout, so an
            # invite link can't be used to guess someone's password.
            if password and is_locked_out(user.email):
                raise Throttled(detail='Too many failed login attempts. Try again later.')
            if not password or not user.check_password(password):
                if password:
                    record_failure(user.email)
                raise serializers.ValidationError(
                    {
                        'password': (
                            'This email already has an account. Enter its '
                            'current password to accept.'
                        )
                    }
                )
            if not user.is_active:
                raise serializers.ValidationError(
                    {'token': 'This account is disabled. Contact the school.'}
                )
            if SchoolMembership.objects.filter(user=user, is_active=True).exists():
                raise serializers.ValidationError(
                    {
                        'token': (
                            'This email already has a membership at this school.'
                        )
                    }
                )

        attrs['invite'] = invite
        attrs['existing_user'] = user
        return attrs

    @transaction.atomic
    def save(self, **kwargs):
        # Re-load under row lock so concurrent accepts cannot double-use a token.
        invite = StaffInvite.objects.select_for_update().get(
            pk=self.validated_data['invite'].pk
        )
        invite.mark_expired_if_needed()
        if invite.status != StaffInvite.Status.PENDING:
            raise serializers.ValidationError(
                {'token': 'This invitation is no longer valid.'}
            )

        existing_user = self.validated_data['existing_user']
        created_user = False

        if existing_user is None:
            # A name typed on the accept page wins over one from a staff import.
            user = User.objects.create_user(
                email=invite.email,
                password=self.validated_data['password'],
                first_name=self.validated_data.get('first_name') or invite.first_name,
                last_name=self.validated_data.get('last_name') or invite.last_name,
            )
            created_user = True
        else:
            user = existing_user
            if SchoolMembership.objects.filter(user=user, is_active=True).exists():
                raise serializers.ValidationError(
                    {
                        'token': (
                            'This email already has a membership at this school.'
                        )
                    }
                )
            updates = []
            first_name = self.validated_data.get('first_name') or invite.first_name
            last_name = self.validated_data.get('last_name') or invite.last_name
            if first_name and not user.first_name:
                user.first_name = first_name
                updates.append('first_name')
            if last_name and not user.last_name:
                user.last_name = last_name
                updates.append('last_name')
            if updates:
                user.save(update_fields=updates)

        # A deactivated former member is re-activated with the invited role
        # (one membership row per user per school).
        membership, _created = SchoolMembership.objects.update_or_create(
            user=user,
            defaults={'role': invite.role, 'is_active': True},
        )

        invite.status = StaffInvite.Status.ACCEPTED
        invite.accepted_at = timezone.now()
        invite.save(update_fields=['status', 'accepted_at'])

        from memberships.audit import log_membership_action
        from memberships.models import MembershipAuditLog
        from memberships.staff_import import apply_pending_assignments

        assigned, skipped = apply_pending_assignments(invite, user)
        log_membership_action(
            MembershipAuditLog.Action.INVITE_ACCEPTED,
            membership=membership,
            details={
                'role': invite.role,
                'invite_id': str(invite.pk),
                'assigned': assigned,
                'skipped': skipped,
            },
        )

        return {
            'user': user,
            'membership': membership,
            'invite': invite,
            'created_user': created_user,
            'assigned': assigned,
            'skipped': skipped,
        }


PARENT_SIGNUP_SALT = 'memberships.parent-signup'


def make_parent_signup_token(*, email, schema_name, first_name='', last_name='', codes=()):
    from django.core import signing

    payload = {'e': email, 's': schema_name, 'f': first_name, 'l': last_name}
    if codes:
        # Linking codes from the invite link; redeemed once the email is confirmed.
        payload['c'] = list(codes)
    return signing.dumps(
        payload,
        salt=PARENT_SIGNUP_SALT,
        compress=True,
    )


class ParentSignupSerializer(serializers.Serializer):
    """
    Step 1 of parent self-signup (audit C-1 / H-3).

    Takes the email (and optional names) only. Nothing is created and no
    password is checked here: the view emails a signed confirmation link
    to the address, and the response is the same whether or not the email
    already has an account. Step 2 is ``ParentSignupConfirmSerializer``.
    """

    email = serializers.EmailField()
    first_name = serializers.CharField(
        required=False, allow_blank=True, default='', max_length=150,
    )
    last_name = serializers.CharField(
        required=False, allow_blank=True, default='', max_length=150,
    )
    # Linking codes from an invite link (?codes=A,B). Not checked here, so
    # the response says nothing about which codes exist; they are redeemed
    # after the email is confirmed.
    codes = serializers.JSONField(required=False, default=list)

    def validate_email(self, value):
        return User.objects.normalize_email(value).strip()

    def validate_codes(self, value):
        from academics.serializers import clean_linking_codes

        return clean_linking_codes(value)

    def validate(self, attrs):
        if connection.schema_name == get_public_schema_name():
            raise serializers.ValidationError(
                'Parent signup requires a school tenant (X-Tenant-Slug).'
            )
        return attrs


class ParentSignupConfirmSerializer(serializers.Serializer):
    """
    Step 2: the emailed token proves the caller owns the email.

    New email: ``password`` is required and becomes the account password.
    Existing account (e.g. a parent at another school): the token alone
    attaches a parent membership here; the existing password is unchanged.
    """

    token = serializers.CharField()
    password = serializers.CharField(write_only=True, required=False, allow_blank=False)
    first_name = serializers.CharField(
        required=False, allow_blank=True, max_length=150,
    )
    last_name = serializers.CharField(
        required=False, allow_blank=True, max_length=150,
    )

    def validate(self, attrs):
        from django.conf import settings
        from django.core import signing

        invalid = serializers.ValidationError(
            {'token': 'This confirmation link is invalid or has expired.'}
        )
        try:
            payload = signing.loads(
                attrs['token'],
                salt=PARENT_SIGNUP_SALT,
                max_age=getattr(settings, 'PARENT_SIGNUP_TOKEN_MAX_AGE', 86400),
            )
        except signing.BadSignature:
            raise invalid
        if not isinstance(payload, dict) or payload.get('s') != connection.schema_name:
            raise invalid
        email = payload.get('e') or ''
        if not email:
            raise invalid

        existing = User.objects.filter(email__iexact=email).first()
        if existing is not None:
            if not existing.is_active:
                raise invalid
            if SchoolMembership.objects.filter(user=existing).exists():
                raise serializers.ValidationError(
                    {
                        'token': (
                            'This email already has a membership at this school. '
                            'Please log in instead.'
                        )
                    }
                )
        else:
            password = attrs.get('password')
            if not password:
                raise serializers.ValidationError(
                    {'password': 'Choose a password to finish creating your account.'}
                )
            validate_password(password, user=User(email=email))

        attrs['email'] = email
        attrs['existing_user'] = existing
        codes = payload.get('c') or []
        attrs['codes'] = [str(c) for c in codes][:10] if isinstance(codes, list) else []
        attrs.setdefault('first_name', payload.get('f') or '')
        attrs.setdefault('last_name', payload.get('l') or '')
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        existing = validated_data['existing_user']
        created_user = False

        if existing is None:
            user = User.objects.create_user(
                email=validated_data['email'],
                password=validated_data['password'],
                first_name=validated_data.get('first_name') or '',
                last_name=validated_data.get('last_name') or '',
            )
            created_user = True
        else:
            user = existing
            if SchoolMembership.objects.filter(user=user).exists():
                raise serializers.ValidationError(
                    {
                        'token': (
                            'This email already has a membership at this school. '
                            'Please log in instead.'
                        )
                    }
                )
            updates = []
            first_name = validated_data.get('first_name') or ''
            last_name = validated_data.get('last_name') or ''
            if first_name and not user.first_name:
                user.first_name = first_name
                updates.append('first_name')
            if last_name and not user.last_name:
                user.last_name = last_name
                updates.append('last_name')
            if updates:
                user.save(update_fields=updates)

        membership = SchoolMembership.objects.create(
            user=user,
            role=SchoolMembership.Role.PARENT,
            is_active=True,
        )
        from academics.serializers import redeem_codes_for_parent

        linked, not_linked = redeem_codes_for_parent(user, validated_data.get('codes') or [])
        return {
            'user': user,
            'membership': membership,
            'created_user': created_user,
            'linked': linked,
            'not_linked': not_linked,
        }
