import secrets
import string
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone


def _default_linking_code_expiry():
    days = getattr(settings, 'LINKING_CODE_EXPIRY_DAYS', 30)
    return timezone.now() + timedelta(days=days)


def _generate_linking_code(length=8):
    """8-char alphanumeric code (uppercase letters + digits), excluding ambiguous chars."""
    alphabet = string.ascii_uppercase + string.digits
    # Drop 0/O/1/I to reduce handoff confusion when admins dictate codes to parents.
    alphabet = alphabet.replace('0', '').replace('O', '').replace('1', '').replace('I', '')
    return ''.join(secrets.choice(alphabet) for _ in range(length))


class Session(models.Model):
    """Academic year / session (e.g. 2026/2027). Tenant-scoped."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ['-start_date']
        constraints = [
            models.UniqueConstraint(fields=['name'], name='uniq_session_name'),
        ]

    def __str__(self):
        return self.name


class Term(models.Model):
    """Term within a session (1st / 2nd / 3rd)."""

    class Name(models.TextChoices):
        FIRST = '1st', '1st'
        SECOND = '2nd', '2nd'
        THIRD = '3rd', '3rd'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        Session,
        on_delete=models.CASCADE,
        related_name='terms',
    )
    name = models.CharField(max_length=10, choices=Name.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=False, db_index=True)
    # MVP denominator for attendance % — no academic calendar module yet.
    # Admin sets instructional-day count manually; national/calendar sync is out of scope.
    total_school_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text=(
            'Admin-set count of instructional days in this term. '
            'Denominator for attendance percentage. Set manually — there is '
            'no school calendar / holiday module in MVP.'
        ),
    )

    class Meta:
        ordering = ['session', 'start_date']
        constraints = [
            models.UniqueConstraint(
                fields=['session', 'name'],
                name='uniq_term_session_name',
            ),
        ]

    def __str__(self):
        return f'{self.session.name} — {self.name}'


class BellSchedule(models.Model):
    """
    A set of bell times (item 14a), e.g. "Junior secondary". Each class
    level follows one; the same periods run Monday to Friday.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=60)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['name'], name='uniq_bell_schedule_name'),
        ]

    def __str__(self):
        return self.name


class BellPeriod(models.Model):
    """One period of a bell schedule: a lesson, or a break such as assembly."""

    class Kind(models.TextChoices):
        LESSON = 'lesson', 'Lesson'
        BREAK = 'break', 'Break'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    schedule = models.ForeignKey(BellSchedule, on_delete=models.CASCADE, related_name='periods')
    label = models.CharField(max_length=30)
    start_time = models.TimeField()
    end_time = models.TimeField()
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.LESSON)

    class Meta:
        ordering = ['schedule', 'start_time']

    def __str__(self):
        return f'{self.schedule.name} {self.label} {self.start_time:%H:%M}–{self.end_time:%H:%M}'


class ClassLevel(models.Model):
    """Year group / class level (e.g. JSS1, SS2)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=50)
    # Where the class sits in the school, Nursery 1 first (academics.class_order).
    # Lists and rollover's "moves up to" follow it.
    order = models.PositiveIntegerField(default=0)
    # The subjects every arm of this class takes (academics page, Classes tab).
    # The assignments page shows each one that has no teacher yet.
    subjects = models.ManyToManyField('Subject', blank=True, related_name='class_levels')
    # Item 14a. Null means "the school's first schedule" (see academics.timetable).
    bell_schedule = models.ForeignKey(
        BellSchedule, on_delete=models.SET_NULL, null=True, blank=True, related_name='class_levels',
    )

    class Meta:
        ordering = ['order', 'name']
        constraints = [
            models.UniqueConstraint(fields=['name'], name='uniq_classlevel_name'),
        ]

    def save(self, *args, **kwargs):
        placing = self._state.adding and not self.order
        super().save(*args, **kwargs)
        if placing:
            from academics.class_order import place_new_level

            place_new_level(self)

    def __str__(self):
        return self.name


class Arm(models.Model):
    """Stream / arm within a class level (e.g. A, B)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    class_level = models.ForeignKey(
        ClassLevel,
        on_delete=models.CASCADE,
        related_name='arms',
    )
    name = models.CharField(max_length=50)

    class Meta:
        ordering = ['class_level', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['class_level', 'name'],
                name='uniq_arm_classlevel_name',
            ),
        ]

    def __str__(self):
        return f'{self.class_level.name}{self.name}'


class Subject(models.Model):
    """Subject offered by the school."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['code'], name='uniq_subject_code'),
        ]

    def save(self, *args, **kwargs):
        # One spelling per code, so "mth" can't sit beside "MTH".
        self.code = (self.code or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.code} — {self.name}'


class ClassSubjectAssignment(models.Model):
    """
    Which teacher teaches which subject to which class arm for a term.

    Tenant-scoped. Foundation for scoping every teacher-facing assessment
    endpoint: a teacher may only enter/view marks for combinations they are
    assigned to here.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='class_subject_assignments',
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        related_name='class_subject_assignments',
    )
    class_level = models.ForeignKey(
        ClassLevel,
        on_delete=models.PROTECT,
        related_name='class_subject_assignments',
    )
    arm = models.ForeignKey(
        Arm,
        on_delete=models.PROTECT,
        related_name='class_subject_assignments',
    )
    term = models.ForeignKey(
        Term,
        on_delete=models.PROTECT,
        related_name='class_subject_assignments',
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['term', 'class_level', 'arm', 'subject']
        constraints = [
            # One teacher owns a subject for a given arm+term (no double-booking).
            models.UniqueConstraint(
                fields=['subject', 'class_level', 'arm', 'term'],
                name='uniq_csa_subject_class_arm_term',
            ),
        ]

    def __str__(self):
        return (
            f'{self.teacher} → {self.subject} / {self.class_level}{self.arm} '
            f'({self.term})'
        )


class ClassTeacherAssignment(models.Model):
    """
    Which teacher is the form/class teacher for a class arm in a term.

    Tenant-scoped. Distinct from ``ClassSubjectAssignment``: attendance is
    taken once per class/arm/day by the form teacher, who may or may not
    teach any subject in that class. Source of truth for attendance-marking
    authority (Phase 3).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='class_teacher_assignments',
    )
    class_level = models.ForeignKey(
        ClassLevel,
        on_delete=models.PROTECT,
        related_name='class_teacher_assignments',
    )
    arm = models.ForeignKey(
        Arm,
        on_delete=models.PROTECT,
        related_name='class_teacher_assignments',
    )
    term = models.ForeignKey(
        Term,
        on_delete=models.PROTECT,
        related_name='class_teacher_assignments',
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['term', 'class_level', 'arm']
        constraints = [
            # One form/class teacher per arm+term (no double-booking).
            models.UniqueConstraint(
                fields=['class_level', 'arm', 'term'],
                name='uniq_cta_class_arm_term',
            ),
        ]

    def __str__(self):
        return (
            f'{self.teacher} → form teacher / {self.class_level}{self.arm} '
            f'({self.term})'
        )


class StudentManager(models.Manager):
    """
    The students a school works with. Leaves out students the school deleted
    whose name is kept only on their payment records (``Student.removed_at``);
    use ``Student.all_students`` for those.
    """

    def get_queryset(self):
        return super().get_queryset().filter(removed_at__isnull=True)

    @transaction.atomic
    def create_with_linking_code(self, **kwargs):
        """
        Create a Student and immediately generate an unused linking code.

        Prompt 6 admin Student create should use this (or call
        ``student.generate_unused_linking_code()`` after create).
        """
        student = self.create(**kwargs)
        student.generate_unused_linking_code()
        return student


class Student(models.Model):
    """Learner profile. Tenant-scoped; admission_number unique per school."""

    class Gender(models.TextChoices):
        MALE = 'male', 'Male'
        FEMALE = 'female', 'Female'
        OTHER = 'other', 'Other'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    # Empty only on a removed student (see removed_at).
    date_of_birth = models.DateField(null=True)
    gender = models.CharField(max_length=20, choices=Gender.choices)
    admission_number = models.CharField(max_length=50, db_index=True)
    admission_date = models.DateField()
    # Deleted by the school while payment records still name the student.
    # Everything but the name, admission number and those records is gone;
    # the rest goes once the records are old enough (academics/removal.py).
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = StudentManager()
    all_students = models.Manager()

    class Meta:
        ordering = ['last_name', 'first_name']
        constraints = [
            models.UniqueConstraint(
                fields=['admission_number'],
                condition=models.Q(removed_at__isnull=True),
                name='uniq_student_admission_number',
            ),
        ]

    def __str__(self):
        return f'{self.last_name}, {self.first_name} ({self.admission_number})'

    def generate_unused_linking_code(self, max_attempts=20):
        """
        Create a new unused ``StudentLinkingCode`` bound to this student.

        Called automatically from ``StudentManager.create_with_linking_code``;
        Prompt 6 Student create / enrollment flows should use that path.
        """
        return StudentLinkingCode.generate_unused(student=self, max_attempts=max_attempts)


class Guardian(models.Model):
    """
    Guardian / parent contact for students in this school.

    ``user`` is the parent account once they have signed up and redeemed a
    linking code. It is nullable so an admin can pre-create a guardian record
    (name/phone) before the parent User exists (Prompt 6).
    """

    class Relationship(models.TextChoices):
        MOTHER = 'mother', 'Mother'
        FATHER = 'father', 'Father'
        GUARDIAN = 'guardian', 'Guardian'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='guardians',
    )
    # Set by admin when pre-creating a guardian before the parent User exists.
    full_name = models.CharField(max_length=255, blank=True, default='')
    relationship_to_student = models.CharField(
        max_length=20,
        choices=Relationship.choices,
        default=Relationship.GUARDIAN,
    )
    phone_number = models.CharField(max_length=30, blank=True, default='')
    # Contact email captured before the parent signs up (student import or the
    # contact form), used to send the parent invite. Once linked, the parent's
    # own account email is used for notifications.
    email = models.EmailField(blank=True, default='')
    # The parent's own choice of channels (item 12g). Staff can't change these.
    notify_email = models.BooleanField(default=True)
    notify_whatsapp = models.BooleanField(default=True)

    class Meta:
        ordering = ['full_name', 'phone_number', 'id']
        constraints = [
            # One guardian profile per parent User within a tenant (when linked).
            models.UniqueConstraint(
                fields=['user'],
                condition=models.Q(user__isnull=False),
                name='uniq_guardian_user_when_set',
            ),
        ]

    def __str__(self):
        if self.user_id:
            who = self.user.email
        else:
            who = self.full_name or self.phone_number or self.email or str(self.id)
        return f'{who} ({self.relationship_to_student})'


class StudentGuardianLink(models.Model):
    """
    Actual parent↔student relationship created when a linking code is redeemed
    (or when an admin pre-associates a guardian with a student).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name='guardian_links',
    )
    guardian = models.ForeignKey(
        Guardian,
        on_delete=models.CASCADE,
        related_name='student_links',
    )
    is_primary_contact = models.BooleanField(default=False)

    class Meta:
        ordering = ['student', '-is_primary_contact']
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'guardian'],
                name='uniq_student_guardian_link',
            ),
        ]

    def __str__(self):
        return f'{self.guardian} ↔ {self.student}'


class Enrollment(models.Model):
    """Student placement in a class arm for a session/term."""

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        WITHDRAWN = 'withdrawn', 'Withdrawn'
        GRADUATED = 'graduated', 'Graduated'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name='enrollments',
    )
    class_level = models.ForeignKey(
        ClassLevel,
        on_delete=models.PROTECT,
        related_name='enrollments',
    )
    arm = models.ForeignKey(
        Arm,
        on_delete=models.PROTECT,
        related_name='enrollments',
    )
    session = models.ForeignKey(
        Session,
        on_delete=models.PROTECT,
        related_name='enrollments',
    )
    term = models.ForeignKey(
        Term,
        on_delete=models.PROTECT,
        related_name='enrollments',
    )
    enrolled_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    class Meta:
        ordering = ['-enrolled_at']
        constraints = [
            # At most one active enrollment per student per session+term.
            models.UniqueConstraint(
                fields=['student', 'session', 'term'],
                condition=models.Q(status='active'),
                name='uniq_active_enrollment_student_session_term',
            ),
        ]

    def __str__(self):
        return (
            f'{self.student} → {self.class_level}/{self.arm} '
            f'({self.session} {self.term}) [{self.status}]'
        )


def _merge_contact_into(contact, guardian):
    """
    Fold a school-held contact (no account) into a parent's Guardian.

    Used when a parent who is already linked to one child redeems the code of
    a sibling whose contact the school typed in separately. The contact's
    student links move to the parent's Guardian, blank details are filled
    from the contact, and the empty contact is deleted.
    """
    for link in list(contact.student_links.all()):
        existing = StudentGuardianLink.objects.filter(student_id=link.student_id, guardian=guardian).first()
        if existing is None:
            link.guardian = guardian
            link.save(update_fields=['guardian'])
            continue
        if link.is_primary_contact and not existing.is_primary_contact:
            existing.is_primary_contact = True
            existing.save(update_fields=['is_primary_contact'])
        link.delete()
    changed = []
    for field in ('full_name', 'phone_number', 'email'):
        if not getattr(guardian, field) and getattr(contact, field):
            setattr(guardian, field, getattr(contact, field))
            changed.append(field)
    if changed:
        guardian.save(update_fields=changed)
    if not contact.student_links.exists():
        contact.delete()


class StudentLinkingCode(models.Model):
    """
    School-issued single-use code that links a parent User to a student.

    Tenant-scoped. Redeeming a code creates/attaches Guardian + StudentGuardianLink.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=8, unique=True, db_index=True)
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='linking_codes',
    )
    is_used = models.BooleanField(default=False, db_index=True)
    used_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='redeemed_linking_codes',
    )
    used_at = models.DateTimeField(null=True, blank=True)
    # Unused codes stop working after LINKING_CODE_EXPIRY_DAYS (audit M-8).
    expires_at = models.DateTimeField(default=_default_linking_code_expiry)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def is_expired(self):
        return timezone.now() >= self.expires_at

    def __str__(self):
        status = 'used' if self.is_used else 'unused'
        return f'{self.code} ({status})'

    @classmethod
    def generate_unused(cls, student=None, max_attempts=20):
        """
        Create a new unused linking code, optionally pre-bound to a Student.

        Prefer ``Student.generate_unused_linking_code()`` /
        ``Student.objects.create_with_linking_code(...)`` from call sites.
        """
        for _ in range(max_attempts):
            code = _generate_linking_code()
            if not cls.objects.filter(code=code).exists():
                return cls.objects.create(code=code, student=student)
        raise RuntimeError('Could not generate a unique student linking code.')

    def mark_redeemed(self, user):
        """Mark this code used by ``user``. Caller must hold a row lock."""
        self.is_used = True
        self.used_by = user
        self.used_at = timezone.now()
        self.save(update_fields=['is_used', 'used_by', 'used_at'])

    @transaction.atomic
    def redeem_for_parent(self, user, *, relationship=None, is_primary_contact=True):
        """
        Mark code used and establish Guardian + StudentGuardianLink for ``user``.

        Requires ``self.student`` to be set. Caller should ``select_for_update``.
        """
        if self.student_id is None:
            raise ValueError('Linking code is not bound to a student.')
        if self.is_used:
            raise ValueError('Linking code already used.')

        rel = relationship or Guardian.Relationship.GUARDIAN
        guardian = Guardian.objects.filter(user=user).first()
        # The contact the school already holds for this student (from the
        # import or the contact form), not yet tied to an account. The parent
        # takes it over, so the student keeps one guardian with the phone
        # number and email the school typed in.
        contact = (
            Guardian.objects.filter(student_links__student=self.student, user__isnull=True)
            .order_by('-student_links__is_primary_contact')
            .first()
        )
        # A contact the school attached to several students only passes on
        # this student: redeeming one child's code must not open the others.
        shared = contact is not None and contact.student_links.exclude(student=self.student).exists()
        if contact is not None and guardian is None and not shared:
            contact.user = user
            contact.save(update_fields=['user'])
            guardian = contact
        elif contact is not None and not shared:
            _merge_contact_into(contact, guardian)
        if guardian is None:
            source = contact if shared else None
            guardian = Guardian.objects.create(
                user=user,
                relationship_to_student=source.relationship_to_student if source else rel,
                full_name=source.full_name if source else '',
                phone_number=source.phone_number if source else '',
                email=source.email if source else '',
            )
        if shared:
            contact_link = StudentGuardianLink.objects.filter(student=self.student, guardian=contact).first()
            if contact_link is not None:
                is_primary_contact = is_primary_contact or contact_link.is_primary_contact
                contact_link.delete()
        link, _created = StudentGuardianLink.objects.get_or_create(
            student=self.student,
            guardian=guardian,
            defaults={'is_primary_contact': is_primary_contact},
        )
        if is_primary_contact and not link.is_primary_contact:
            link.is_primary_contact = True
            link.save(update_fields=['is_primary_contact'])
        if link.is_primary_contact:
            StudentGuardianLink.objects.filter(
                student=self.student, is_primary_contact=True,
            ).exclude(pk=link.pk).update(is_primary_contact=False)
        self.mark_redeemed(user)
        return guardian


class SchoolProfile(models.Model):
    """
    One row per school (tenant schema): contact details, motto and the images
    printed on report cards and receipts. The school's name stays on the
    platform ``Tenant`` record.

    Images live in object storage (R2 in production, MEDIA_ROOT locally)
    under ``{schema}/branding/``; this row keeps only their keys. They are
    checked and resized on upload and served only through the API.
    """

    SINGLETON_KEY = 1

    id = models.PositiveSmallIntegerField(primary_key=True, default=SINGLETON_KEY, editable=False)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    motto = models.CharField(max_length=200, blank=True)
    principal_name = models.CharField(max_length=150, blank=True)
    principal_title = models.CharField(max_length=80, blank=True, default='Principal')
    logo_key = models.CharField(max_length=255, blank=True, editable=False)
    logo_content_type = models.CharField(max_length=40, blank=True)
    logo_updated_at = models.DateTimeField(null=True, blank=True)
    signature_key = models.CharField(max_length=255, blank=True, editable=False)
    signature_content_type = models.CharField(max_length=40, blank=True)
    signature_updated_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )
    # Onboarding (academics/setup.py). Step states are worked out from the
    # school's data; only skipping a step and finishing setup are stored.
    setup_completed_at = models.DateTimeField(null=True, blank=True)
    setup_completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
    )
    setup_skipped = models.JSONField(default=list, blank=True)

    def __str__(self):
        return 'School profile'

    @classmethod
    def load(cls) -> 'SchoolProfile':
        obj, _ = cls.objects.get_or_create(pk=cls.SINGLETON_KEY)
        return obj


class DataExportLog(models.Model):
    """
    Who downloaded which CSV export, with the filters they used.

    One row per download. Finance exports are also written to the finance
    log so the bursar and admin see them there.
    """

    class Kind(models.TextChoices):
        STUDENTS = 'students', 'Students'
        INVOICES = 'invoices', 'Invoices'
        PAYMENTS = 'payments', 'Payments'
        CLASS_RESULTS = 'class_results', 'Class results'
        FEES_OWED = 'fees_owed', 'Fees owed'
        COLLECTIONS = 'collections', 'Collections report'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=30, choices=Kind.choices, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='+',
    )
    filters = models.JSONField(default=dict, blank=True)
    row_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.kind} export by {self.actor_id} at {self.created_at}'


class ActivityLog(models.Model):
    """
    School-wide admin actions that have no audit table of their own:
    term rollovers and promotions, student imports, and results being
    published or unpublished. Shown in the admin activity log.
    """

    class Action(models.TextChoices):
        ROLLOVER_RUN = 'rollover_run', 'Term rollover run'
        PROMOTION_RUN = 'promotion_run', 'Promotion run'
        STUDENTS_IMPORTED = 'students_imported', 'Students imported'
        RESULTS_PUBLISHED = 'results_published', 'Results published'
        RESULTS_UNPUBLISHED = 'results_unpublished', 'Results unpublished'
        REPORT_CARDS_REGENERATED = 'report_cards_regenerated', 'Report cards regenerated'
        CALENDAR_ADDED = 'calendar_added', 'Calendar entry added'
        CALENDAR_CHANGED = 'calendar_changed', 'Calendar entry changed'
        CALENDAR_REMOVED = 'calendar_removed', 'Calendar entry removed'
        GRADING_SCALE_CHANGED = 'grading_scale_changed', 'Grading scale changed'
        TRANSCRIPT_ISSUED = 'transcript_issued', 'Transcript issued'
        TRANSCRIPT_DECLINED = 'transcript_declined', 'Transcript request declined'
        TRANSCRIPT_REVOKED = 'transcript_revoked', 'Transcript revoked'
        STUDENT_DELETED = 'student_deleted', 'Student deleted'
        RECORDS_DELETED = 'records_deleted', 'Records deleted'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    action = models.CharField(max_length=30, choices=Action.choices, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='+',
    )
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} by {self.actor_id} at {self.created_at}'


class CalendarEvent(models.Model):
    """
    A dated entry on the school calendar: one day or a range.

    Holidays, mid-term breaks and closures shut the school, so their
    weekdays are not school days, attendance can't be marked on them, and
    marks already on them are left out of attendance counts. Events (sports
    day, PTA meeting) are shown on the calendar but keep the school open.
    Events are not tied to a term; a term uses whichever overlap its dates.
    """

    class Kind(models.TextChoices):
        HOLIDAY = 'holiday', 'Public holiday'
        MIDTERM = 'midterm', 'Mid-term break'
        CLOSURE = 'closure', 'School closed'
        EVENT = 'event', 'Event (school open)'

    CLOSED_KINDS = (Kind.HOLIDAY, Kind.MIDTERM, Kind.CLOSURE)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=120)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    start_date = models.DateField(db_index=True)
    end_date = models.DateField(db_index=True)
    notes = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='+',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['start_date', 'end_date', 'title']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F('start_date')),
                name='calendar_event_end_after_start',
            ),
        ]

    def __str__(self):
        return f'{self.title} ({self.start_date}–{self.end_date})'

    @property
    def closes_school(self):
        return self.kind in self.CLOSED_KINDS


class TimetableSlot(models.Model):
    """
    One lesson on a class's timetable for a term (item 14b). The teacher is
    not stored: it comes from ``ClassSubjectAssignment`` for the same
    subject, class and term, so changing an assignment updates the timetable.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name='timetable_slots')
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='timetable_slots')
    arm = models.ForeignKey(Arm, on_delete=models.CASCADE, related_name='timetable_slots')
    weekday = models.PositiveSmallIntegerField()  # 1 Monday … 5 Friday
    period = models.ForeignKey(BellPeriod, on_delete=models.PROTECT, related_name='slots')
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name='timetable_slots')

    class Meta:
        ordering = ['term', 'class_level', 'arm', 'weekday', 'period__start_time']
        constraints = [
            models.UniqueConstraint(
                fields=['term', 'arm', 'weekday', 'period'], name='uniq_timetable_cell',
            ),
            models.CheckConstraint(
                condition=models.Q(weekday__gte=1, weekday__lte=5), name='timetable_weekday_mon_fri',
            ),
        ]

    def __str__(self):
        return f'{self.term_id} {self.class_level_id}/{self.arm_id} day {self.weekday} {self.period_id}'


class SubjectPeriodTarget(models.Model):
    """How many lessons a week a subject should get in a class level (item 14b)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='period_targets')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='period_targets')
    periods_per_week = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['class_level', 'subject'], name='uniq_period_target'),
        ]
