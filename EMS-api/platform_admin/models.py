import uuid

from django.db import models
from django_tenants.models import DomainMixin, TenantMixin
from django_tenants.utils import get_public_schema_name, schema_context


class Tenant(TenantMixin):
    """
    School tenant (public schema). ``schema_name`` is inherited from TenantMixin.
    TenantMixin is abstract and does not define a primary key, so we use a UUID PK.
    """

    class CreatedVia(models.TextChoices):
        PLATFORM = 'platform', 'Platform'
        SELF_SERVE = 'self_serve', 'Self-serve'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    school_name = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    # Who created the school: a platform admin, or its owner from kowe.app/start
    # (EMS-Self-Serve-Signup-Playbook.md, D6).
    created_via = models.CharField(
        max_length=16, choices=CreatedVia.choices, default=CreatedVia.PLATFORM, db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # Finding a school by name on kowe.app/login
    # (EMS-School-Name-Search-Playbook.md, D1): its state (one of
    # platform_admin.states.NG_STATES, or empty), whether its admin lets it be
    # found by name, and the name normalised for search (set in save()).
    state = models.CharField(max_length=40, blank=True)
    listed_by_name = models.BooleanField(default=True)
    search_name = models.CharField(max_length=255, blank=True, editable=False)
    # A school that is leaving: everything it stored is deleted on this day
    # by the nightly clean-up (platform_admin/retention.py). Empty = staying.
    deletion_due_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['school_name']

    def __str__(self):
        return self.school_name

    def save(self, *args, **kwargs):
        from platform_admin.search import normalise_for_search

        self.search_name = normalise_for_search(self.school_name)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and 'school_name' in update_fields:
            kwargs['update_fields'] = {*update_fields, 'search_name'}
        super().save(*args, **kwargs)


class Domain(DomainMixin):
    """Standard django-tenants domain mapping (slug/hostname → Tenant lookup)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        ordering = ['domain']


class SubaccountTenantMap(models.Model):
    """
    Public-schema routing table: Paystack subaccount code → school Tenant.

    The global webhook hits the single API host (no school tenant header), so
    HeaderTenantMiddleware leaves the request on the public schema. After HMAC
    verification, the handler looks up this row in the public schema, THEN
    enters ``schema_context(tenant.schema_name)``.

    Written automatically when Prompt 1 onboarding successfully creates a
    Paystack subaccount (same success path as SchoolPaymentAccount).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subaccount_code = models.CharField(max_length=100, unique=True, db_index=True)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='paystack_subaccounts',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['subaccount_code']

    def __str__(self):
        return f'{self.subaccount_code} → {self.tenant.schema_name}'

    @classmethod
    def upsert(cls, subaccount_code, tenant):
        """
        Write (subaccount_code → tenant) in the PUBLIC schema.

        Safe to call from inside a tenant schema context (onboarding). Uses
        the tenant's PK so we do not pass a tenant-schema model instance
        into a public-schema query.
        """
        tenant_id = tenant.pk if hasattr(tenant, 'pk') else tenant
        with schema_context(get_public_schema_name()):
            obj, _created = cls.objects.update_or_create(
                subaccount_code=subaccount_code,
                defaults={'tenant_id': tenant_id},
            )
            return obj


class WebhookLog(models.Model):
    """
    Public-schema audit log for every Paystack webhook delivery.

    Rows are written even when HMAC fails or the subaccount cannot be
    mapped — a payment that silently fails to route here would never
    reach the school.
    """

    class Outcome(models.TextChoices):
        SIGNATURE_INVALID = 'signature_invalid', 'Signature invalid'
        INVALID_JSON = 'invalid_json', 'Invalid JSON'
        IGNORED_EVENT = 'ignored_event', 'Ignored event'
        UNKNOWN_SUBACCOUNT = 'unknown_subaccount', 'Unknown subaccount'
        MISSING_REFERENCE = 'missing_reference', 'Missing reference'
        UNKNOWN_REFERENCE = 'unknown_reference', 'Unknown reference'
        REJECTED = 'rejected', 'Rejected after verify'
        APPLIED = 'applied', 'Applied'
        ERROR = 'error', 'Error'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)
    signature_valid = models.BooleanField()
    event = models.CharField(max_length=100, blank=True)
    reference = models.CharField(max_length=100, blank=True, db_index=True)
    subaccount_code = models.CharField(max_length=100, blank=True)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='webhook_logs',
    )
    outcome = models.CharField(max_length=32, choices=Outcome.choices, db_index=True)
    error_message = models.TextField(blank=True)
    payload = models.TextField(
        blank=True,
        help_text='Raw request body (truncated). Stored even when HMAC fails.',
    )

    class Meta:
        ordering = ['-received_at']

    def __str__(self):
        return f'{self.outcome} {self.event or "-"} {self.reference or "-"}'

    @classmethod
    def record(cls, **kwargs):
        """Insert a log row in the public schema regardless of current search_path."""
        with schema_context(get_public_schema_name()):
            return cls.objects.create(**kwargs)


class PlatformTransactionLog(models.Model):
    """
    Public-schema ledger of platform commission earned on Paystack fees.

    Written once per successful online payment from
    ``finance.services.verify_and_apply_payment`` (the shared apply path for
    the return-flow verify endpoint AND the global webhook). Manual cash /
    transfer recordings do not generate commission and must not write here.

    Living in the public schema means the platform revenue dashboard can
    aggregate across schools without iterating tenant schemas.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='platform_transactions',
    )
    # Filled in when the school is deleted, so Kowe's own accounts still say
    # which school a payment was for. The row holds no student or parent data.
    school_name = models.CharField(max_length=255, blank=True)
    payment_reference = models.CharField(max_length=100, unique=True, db_index=True)
    gross_amount = models.DecimalField(max_digits=12, decimal_places=2)
    commission_amount = models.DecimalField(max_digits=12, decimal_places=2)
    net_to_school = models.DecimalField(max_digits=12, decimal_places=2)
    is_estimated = models.BooleanField(
        default=True,
        help_text=(
            'True when commission was computed from the stored percentage; '
            'False when taken from Paystack\'s reported split (audit L-5).'
        ),
    )
    timestamp = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ['-timestamp']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(gross_amount__gt=0),
                name='platform_txn_gross_positive',
            ),
            models.CheckConstraint(
                condition=models.Q(commission_amount__gte=0),
                name='platform_txn_commission_non_negative',
            ),
            models.CheckConstraint(
                condition=models.Q(net_to_school__gte=0),
                name='platform_txn_net_non_negative',
            ),
        ]

    def __str__(self):
        return f'{self.payment_reference} commission={self.commission_amount}'

    @classmethod
    def record_paystack_success(
        cls,
        *,
        tenant_id,
        payment_reference,
        gross_amount,
        commission_amount,
        net_to_school,
        timestamp,
        is_estimated=True,
    ):
        """
        Insert-or-ignore in the public schema.

        Unique on ``payment_reference`` so verify + webhook for the same
        Paystack charge cannot double-count commission. First write wins.
        """
        from django.db import IntegrityError
        from django.utils import timezone as dj_tz

        defaults = {
            'tenant_id': tenant_id,
            'gross_amount': gross_amount,
            'commission_amount': commission_amount,
            'net_to_school': net_to_school,
            'is_estimated': is_estimated,
            'timestamp': timestamp or dj_tz.now(),
        }
        with schema_context(get_public_schema_name()):
            try:
                obj, _created = cls.objects.get_or_create(
                    payment_reference=payment_reference,
                    defaults=defaults,
                )
                return obj
            except IntegrityError:
                return cls.objects.get(payment_reference=payment_reference)


class PlatformAuditLog(models.Model):
    """
    Public-schema record of operator actions on schools.

    Keeps a snapshot of the school name and schema so entries survive the
    school being deleted (``tenant`` is then null).
    """

    class Action(models.TextChoices):
        PROVISIONED = 'provisioned', 'School created'
        RENAMED = 'renamed', 'School renamed'
        DEACTIVATED = 'deactivated', 'School deactivated'
        REACTIVATED = 'reactivated', 'School reactivated'
        ADMIN_INVITED = 'admin_invited', 'Admin invited'
        ADDRESS_CHANGED = 'address_changed', 'Web address changed'
        DELETION_SCHEDULED = 'deletion_scheduled', 'Deletion scheduled'
        DELETION_CANCELLED = 'deletion_cancelled', 'Deletion cancelled'
        DELETED = 'deleted', 'School deleted'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    action = models.CharField(max_length=32, choices=Action.choices, db_index=True)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_entries',
    )
    school_name = models.CharField(max_length=255)
    schema_name = models.CharField(max_length=63)
    actor = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='platform_audit_entries',
    )
    actor_email = models.EmailField(blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} {self.schema_name} by {self.actor_email or "-"}'

    @classmethod
    def record(cls, action, *, tenant, actor=None, **details):
        """Insert in the public schema regardless of the current search_path."""
        with schema_context(get_public_schema_name()):
            return cls.objects.create(
                action=action,
                tenant_id=tenant.pk if tenant is not None else None,
                school_name=getattr(tenant, 'school_name', '') or details.pop('school_name', ''),
                schema_name=getattr(tenant, 'schema_name', '') or details.pop('schema_name', ''),
                actor=actor,
                actor_email=getattr(actor, 'email', '') or '',
                details={k: (str(v) if v is not None else None) for k, v in details.items()},
            )


class SchoolSignup(models.Model):
    """
    A school owner's self-serve signup from kowe.app/start (public schema).

    Holds everything before the school exists: who is signing up, the
    hashed email code, and (once verified) the school they asked for.
    No ``User`` is created until the email is proved and a password is
    checked (EMS-Self-Serve-Signup-Playbook.md, D4/D5). ``ready`` rows are
    kept as the record of who created which school; the rest are purged
    after a day (``platform_admin.purge_stale_signups``).
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting for email code'
        VERIFIED = 'verified', 'Email confirmed'
        PROVISIONING = 'provisioning', 'Creating the school'
        READY = 'ready', 'School ready'
        FAILED = 'failed', 'Failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(db_index=True)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, help_text='E.164, Nigerian (+234…).')
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True,
    )

    # Email code: 6 digits, stored hashed, 15 minutes, 5 tries.
    code_hash = models.CharField(max_length=128)
    code_sent_at = models.DateTimeField()
    code_expires_at = models.DateTimeField()
    code_attempts = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)

    # The school asked for (filled by the create step).
    school_name = models.CharField(max_length=255, blank=True)
    slug = models.CharField(max_length=40, blank=True, db_index=True)
    sections = models.JSONField(default=list, blank=True)
    state = models.CharField(max_length=40, blank=True)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    user = models.ForeignKey(
        'accounts.User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='school_signups',
    )
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='signups',
    )
    error_message = models.TextField(blank=True)

    # One-time hand-off ticket to {slug}.kowe.app/welcome (D9), hashed.
    handoff_hash = models.CharField(max_length=64, blank=True)
    handoff_expires_at = models.DateTimeField(null=True, blank=True)
    handoff_used_at = models.DateTimeField(null=True, blank=True)

    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Statuses that hold ``slug`` so no one else can take it (D7).
    HOLDING_STATUSES = (Status.VERIFIED, Status.PROVISIONING)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            # Two owners racing for one address: the second insert fails.
            models.UniqueConstraint(
                fields=['slug'],
                condition=models.Q(status__in=['verified', 'provisioning']) & ~models.Q(slug=''),
                name='uniq_schoolsignup_held_slug',
            ),
        ]

    def __str__(self):
        return f'{self.email} ({self.get_status_display()})'
