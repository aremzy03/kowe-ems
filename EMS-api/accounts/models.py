import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models, transaction
from django.utils import timezone


class UserManager(BaseUserManager):
    """Manager for email-based User identity (shared/public schema)."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError('Users must have an email address.')
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        extra_fields.setdefault('is_active', True)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    Shared identity only (public schema). School roles live on per-tenant
    SchoolMembership — not on this model.

    ``is_platform_admin`` is the Phase 4 exception: platform operators have
    no SchoolMembership. They authenticate on the public host
    (PUBLIC_SCHEMA_URLCONF) and are gated by this flag, not a tenant role.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, db_index=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_platform_admin = models.BooleanField(
        default=False,
        help_text=(
            'Platform operator (not school staff). Can log in on the public '
            'platform host without a SchoolMembership and access cross-tenant '
            'revenue. Distinct from is_superuser / Django admin.'
        ),
    )
    analytics_consent = models.BooleanField(
        null=True,
        blank=True,
        default=None,
        help_text=(
            'Current answer to the analytics prompt. Empty: not asked yet, '
            'which counts as no. Change it through record_analytics_consent, '
            'which also keeps the history.'
        ),
    )
    date_joined = models.DateTimeField(default=timezone.now)
    # Set by the nightly clean-up while no school has this person as an active
    # member. Six months later the account is erased (accounts/erasure.py).
    unlinked_since = models.DateTimeField(null=True, blank=True, editable=False)
    # Set once the account is erased. The row stays because school records
    # point at it, but it no longer says who the person was.
    erased_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    class Meta:
        ordering = ['email']
        verbose_name = 'user'
        verbose_name_plural = 'users'

    def __str__(self):
        return self.email

    def record_analytics_consent(self, granted: bool, notice_version: str) -> None:
        """Set the current choice and add it to the history, together."""
        with transaction.atomic():
            self.analytics_consent = granted
            self.save(update_fields=['analytics_consent'])
            AnalyticsConsentRecord.objects.create(
                user=self, granted=granted, notice_version=notice_version
            )

    def get_full_name(self):
        name = f'{self.first_name} {self.last_name}'.strip()
        if name:
            return name
        return 'Deleted account' if self.erased_at else self.email

    def get_short_name(self):
        return self.first_name or self.email


class AnalyticsConsentRecord(models.Model):
    """
    One answer to the analytics prompt: accepted, declined or withdrawn.

    Rows are only ever added. The NDPC's GAID 2025, Art. 17, asks for a record
    of consent, so this says who chose what, when, and which wording they saw.
    """

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='analytics_consent_records'
    )
    granted = models.BooleanField()
    notice_version = models.CharField(
        max_length=32, help_text='Version of the prompt wording the person saw.'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.user_id}: {"accepted" if self.granted else "declined"}'
