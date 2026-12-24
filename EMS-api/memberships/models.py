import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class SchoolMembership(models.Model):
    """
    Per-tenant membership: links a shared User to THIS school with a role.

    Lives in the tenant schema. FK to AUTH_USER_MODEL is a cross-schema
    reference to the public User table (supported by django-tenants).
    """

    class Role(models.TextChoices):
        ADMIN = 'admin', 'Admin'
        TEACHER = 'teacher', 'Teacher'
        BURSAR = 'bursar', 'Bursar'
        PARENT = 'parent', 'Parent'

    STAFF_ROLES = (Role.ADMIN, Role.TEACHER, Role.BURSAR)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='school_memberships',
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['joined_at']
        constraints = [
            models.UniqueConstraint(fields=['user'], name='uniq_schoolmembership_user'),
        ]

    def __str__(self):
        return f'{self.user} ({self.role})'


def _default_invite_token():
    return secrets.token_urlsafe(32)


def _default_invite_expires_at():
    days = getattr(settings, 'STAFF_INVITE_EXPIRY_DAYS', 7)
    return timezone.now() + timedelta(days=days)


class StaffInvite(models.Model):
    """
    Tenant-scoped invitation for staff roles (admin / teacher / bursar).

    Staff are not self-signup; an existing school admin issues an invite.
    The invite token is single-use and time-limited.
    """

    class Role(models.TextChoices):
        ADMIN = 'admin', 'Admin'
        TEACHER = 'teacher', 'Teacher'
        BURSAR = 'bursar', 'Bursar'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        EXPIRED = 'expired', 'Expired'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(db_index=True)
    role = models.CharField(max_length=20, choices=Role.choices)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='staff_invites_sent',
    )
    token = models.CharField(max_length=64, unique=True, default=_default_invite_token, editable=False)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    expires_at = models.DateTimeField(default=_default_invite_expires_at)
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    # From a staff import: used for the new account when the invitee leaves
    # their name blank on the accept page.
    first_name = models.CharField(max_length=150, blank=True, default='')
    last_name = models.CharField(max_length=150, blank=True, default='')
    # Classes a teacher gets once they accept (staff import). Shape:
    # {"term": id, "form_class": {"class_level": id, "arm": id} | None,
    #  "subjects": [{"subject": id, "class_level": id, "arm": id}, ...]}.
    # Held here because assignments point at a User, who doesn't exist yet.
    pending_assignments = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.email} → {self.role} ({self.status})'

    def is_expired(self):
        return timezone.now() >= self.expires_at

    def mark_expired_if_needed(self):
        """Persist EXPIRED when a pending invite has passed expires_at."""
        if self.status == self.Status.PENDING and self.is_expired():
            self.status = self.Status.EXPIRED
            self.save(update_fields=['status'])
        return self.status


class MembershipAuditLog(models.Model):
    """
    Append-only record of staff-access changes in this school: role changes,
    deactivation, invites and two-factor resets. Grades, attendance and
    finance keep their own audit tables; this covers who can sign in as what.
    """

    class Action(models.TextChoices):
        ROLE_CHANGED = 'role_changed', 'Role changed'
        DEACTIVATED = 'deactivated', 'Access removed'
        REACTIVATED = 'reactivated', 'Access restored'
        INVITE_SENT = 'invite_sent', 'Invite sent'
        INVITE_REVOKED = 'invite_revoked', 'Invite revoked'
        TWO_FACTOR_RESET = 'two_factor_reset', 'Two-factor reset'
        INVITE_ACCEPTED = 'invite_accepted', 'Invite accepted'
        STAFF_IMPORTED = 'staff_imported', 'Staff imported'
        SCHOOL_CREATED = 'school_created', 'School created'
        ACCOUNT_DELETED = 'account_deleted', 'Account deleted'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    action = models.CharField(max_length=30, choices=Action.choices, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='membership_audit_entries',
        null=True,
        blank=True,
    )
    membership_id = models.UUIDField(null=True, blank=True, db_index=True)
    target_email = models.EmailField(blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} {self.target_email} {self.created_at:%Y-%m-%d}'
