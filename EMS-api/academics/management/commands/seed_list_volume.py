"""
Fill a tenant with enough rows to exercise every paged list (dev only).

Pagination playbook, Prompt 9. Adds, per run tag:

- ~260 staff memberships and ~260 pending staff invites
- ~1,200 students, each enrolled in up to 3 terms (the current term first)
- an invoice per student for the current term, ~300 manual payments
- ~600 notification logs, ~260 finance audit rows
- ~120 announcements, ~60 transcript requests

Idempotent per ``--tag``: rows are keyed by the tag (emails, admission
numbers, titles…), so a second run tops up what is missing instead of
duplicating. Refuses to run when ``DEBUG`` is False.

Usage::

    python manage.py seed_list_volume --schema testacademy
    python manage.py seed_list_volume --schema testacademy --tag lv2
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import schema_context

STAFF = 260
INVITES = 260
STUDENTS = 1200
PAYMENTS = 300
NOTIFICATIONS = 600
AUDIT_ROWS = 260
ANNOUNCEMENTS = 120
TRANSCRIPT_REQUESTS = 60

FIRST_NAMES = [
    'Adaeze', 'Bola', 'Chinedu', 'Damilola', 'Emeka', 'Funke', 'Gbenga', 'Halima',
    'Ifeoma', 'Jide', 'Kemi', 'Lanre', 'Musa', 'Ngozi', 'Obinna', 'Peace',
    'Quadri', 'Rukayat', 'Segun', 'Tobi', 'Uche', 'Victoria', 'Wale', 'Yemi', 'Zainab',
]
LAST_NAMES = [
    'Adeyemi', 'Bello', 'Chukwu', 'Danjuma', 'Eze', 'Fashola', 'Garba', 'Hassan',
    'Ibrahim', 'Johnson', 'Kalu', 'Lawal', 'Mohammed', 'Nwosu', 'Okafor', 'Olawale',
    'Popoola', 'Salami', 'Tijani', 'Umeh', 'Yusuf',
]


def _name(i):
    return FIRST_NAMES[i % len(FIRST_NAMES)], LAST_NAMES[(i // len(FIRST_NAMES)) % len(LAST_NAMES)]


class Command(BaseCommand):
    help = 'Dev only: add enough rows to a tenant to exercise every paged list.'

    def add_arguments(self, parser):
        parser.add_argument('--schema', required=True, help='Tenant schema name (e.g. testacademy).')
        parser.add_argument(
            '--tag', default='lv',
            help='Run tag. Rerunning with the same tag tops up instead of duplicating.',
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('seed_list_volume only runs with DEBUG=True (dev data).')
        tag = options['tag'].strip().lower()
        if not tag.isalnum() or len(tag) > 8:
            raise CommandError('--tag must be 1-8 letters or digits.')
        with schema_context(options['schema']):
            self.tag = tag
            self._ns = uuid.uuid5(uuid.NAMESPACE_URL, f'kowe-seed-{tag}')
            with transaction.atomic():
                self._run()

    # -- helpers -----------------------------------------------------------

    def _id(self, kind, i):
        """Stable UUID for row ``i`` of ``kind`` in this run tag."""
        return uuid.uuid5(self._ns, f'{kind}-{i}')

    def _say(self, label, made, total):
        self.stdout.write(f'  {label}: +{made} (now {total} from this tag)')

    # -- the run -----------------------------------------------------------

    def _run(self):
        tag = self.tag
        self.stdout.write(f'Seeding list volume, tag "{tag}"…')
        terms = self._terms()
        current = terms[0]
        arms = self._arms()
        staff = self._staff()
        self._invites()
        students = self._students()
        self._enrollments(students, terms, arms)
        invoices = self._invoices(students, current)
        self._payments(invoices, staff[0])
        self._notifications(staff)
        self._audit(staff[0], invoices)
        self._announcements(current, staff[0])
        self._transcript_requests(students)
        self.stdout.write(self.style.SUCCESS('Done.'))

    def _terms(self):
        """The current term first, then up to two earlier ones (created if missing)."""
        from academics.models import Session, Term

        current = Term.objects.filter(is_active=True).first()
        if current is None:
            raise CommandError('This school has no current term. Mark one as current first.')
        terms = [current] + list(
            Term.objects.exclude(pk=current.pk).order_by('-start_date')[:2]
        )
        if len(terms) < 3:
            session, _ = Session.objects.get_or_create(
                name=f'Seed {self.tag}',
                defaults={
                    'start_date': date(2020, 9, 1),
                    'end_date': date(2021, 7, 31),
                },
            )
            for name, month in ((Term.Name.FIRST, 9), (Term.Name.SECOND, 1), (Term.Name.THIRD, 4)):
                if len(terms) >= 3:
                    break
                year = 2020 if month == 9 else 2021
                term, _ = Term.objects.get_or_create(
                    session=session, name=name,
                    defaults={
                        'start_date': date(year, month, 1),
                        'end_date': date(year, month, 1) + timedelta(days=80),
                    },
                )
                if term not in terms:
                    terms.append(term)
        return terms

    def _arms(self):
        from academics.models import Arm, ClassLevel

        arms = list(Arm.objects.select_related('class_level'))
        if arms:
            return arms
        level, _ = ClassLevel.objects.get_or_create(name='JSS1')
        return [Arm.objects.get_or_create(class_level=level, name='A')[0]]

    def _staff(self):
        from memberships.models import SchoolMembership

        User = get_user_model()
        roles = [SchoolMembership.Role.TEACHER] * 8 + [SchoolMembership.Role.BURSAR]
        made = 0
        users = []
        for i in range(STAFF):
            first, last = _name(i)
            user, _ = User.objects.get_or_create(
                email=f'seed-{self.tag}-staff{i:03d}@example.test',
                defaults={'first_name': first, 'last_name': last},
            )
            _, created = SchoolMembership.objects.get_or_create(
                user=user, defaults={'role': roles[i % len(roles)], 'is_active': i % 23 != 0},
            )
            made += created
            users.append(user)
        self._say('staff memberships', made, STAFF)
        return users

    def _invites(self):
        from memberships.models import StaffInvite

        made = 0
        for i in range(INVITES):
            first, last = _name(i + 7)
            _, created = StaffInvite.objects.get_or_create(
                email=f'seed-{self.tag}-invite{i:03d}@example.test',
                status=StaffInvite.Status.PENDING,
                defaults={'role': 'teacher', 'first_name': first, 'last_name': last},
            )
            made += created
        self._say('staff invites', made, INVITES)

    def _students(self):
        from academics.models import Student

        prefix = f'SEED{self.tag.upper()}-'
        have = set(
            Student.objects.filter(admission_number__startswith=prefix)
            .values_list('admission_number', flat=True)
        )
        new = []
        for i in range(STUDENTS):
            number = f'{prefix}{i:04d}'
            if number in have:
                continue
            first, last = _name(i)
            new.append(Student(
                first_name=first, last_name=last,
                date_of_birth=date(2012, 1, 1) + timedelta(days=i % 900),
                gender=Student.Gender.FEMALE if i % 2 else Student.Gender.MALE,
                admission_number=number, admission_date=date(2024, 9, 1),
            ))
        Student.objects.bulk_create(new, batch_size=500)
        self._say('students', len(new), STUDENTS)
        return list(Student.objects.filter(admission_number__startswith=prefix).order_by('admission_number'))

    def _enrollments(self, students, terms, arms):
        from academics.models import Enrollment

        have = set(
            Enrollment.objects.filter(student__in=students).values_list('student_id', 'term_id')
        )
        statuses = [Enrollment.Status.ACTIVE] * 18 + [Enrollment.Status.WITHDRAWN]
        new = []
        for i, student in enumerate(students):
            arm = arms[i % len(arms)]
            for term in terms:
                if (student.pk, term.pk) in have:
                    continue
                new.append(Enrollment(
                    student=student, class_level=arm.class_level, arm=arm,
                    session=term.session, term=term, status=statuses[i % len(statuses)],
                ))
        Enrollment.objects.bulk_create(new, batch_size=500)
        self._say('enrollments', len(new), len(students) * len(terms))

    def _invoices(self, students, term):
        from finance.models import Invoice

        have = set(
            Invoice.objects.filter(student__in=students, term=term).values_list('student_id', flat=True)
        )
        new = [
            Invoice(
                student=s, term=term, status=Invoice.Status.UNPAID,
                total_amount=Decimal('45000.00') + Decimal(i % 5) * Decimal('5000.00'),
            )
            for i, s in enumerate(students) if s.pk not in have
        ]
        Invoice.objects.bulk_create(new, batch_size=500)
        self._say('invoices', len(new), len(students))
        return list(Invoice.objects.filter(student__in=students, term=term).order_by('student__admission_number'))

    def _payments(self, invoices, recorder):
        from finance.models import Payment
        from finance.services import recompute_invoice_payment_status

        made = 0
        for i, invoice in enumerate(invoices[:PAYMENTS]):
            reference = f'SEED-{self.tag}-PAY-{i:04d}'
            if Payment.objects.filter(reference=reference).exists():
                continue
            Payment.objects.create(
                invoice=invoice, reference=reference, status=Payment.Status.SUCCESS,
                amount=invoice.total_amount if i % 3 == 0 else Decimal('20000.00'),
                gateway=Payment.Gateway.MANUAL,
                method=Payment.Method.CASH if i % 2 else Payment.Method.BANK_TRANSFER,
                recorded_by=recorder,
            )
            recompute_invoice_payment_status(invoice)
            made += 1
        self._say('payments', made, min(PAYMENTS, len(invoices)))

    def _notifications(self, staff):
        from communications.models import NotificationLog

        ids = [self._id('notification', i) for i in range(NOTIFICATIONS)]
        have = set(NotificationLog.objects.filter(related_object_id__in=ids).values_list('related_object_id', flat=True))
        statuses = [NotificationLog.Status.SENT] * 6 + [NotificationLog.Status.FAILED]
        triggers = list(NotificationLog.TriggerType.values)
        new = [
            NotificationLog(
                recipient=staff[i % len(staff)], related_object_id=rid,
                channel=NotificationLog.Channel.EMAIL if i % 3 else NotificationLog.Channel.WHATSAPP,
                trigger_type=triggers[i % len(triggers)], status=statuses[i % len(statuses)],
                error_message='Seeded failure' if statuses[i % len(statuses)] == 'failed' else None,
            )
            for i, rid in enumerate(ids) if rid not in have
        ]
        NotificationLog.objects.bulk_create(new, batch_size=500)
        self._say('notification logs', len(new), NOTIFICATIONS)

    def _audit(self, actor, invoices):
        from finance.models import FinanceAuditLog

        ids = [self._id('audit', i) for i in range(AUDIT_ROWS)]
        have = set(FinanceAuditLog.objects.filter(payment_id__in=ids).values_list('payment_id', flat=True))
        new = [
            FinanceAuditLog(
                action=FinanceAuditLog.Action.GATEWAY_CHECKED, actor=actor,
                invoice_id=invoices[i % len(invoices)].pk if invoices else None,
                payment_id=pid, details={'seed': self.tag},
            )
            for i, pid in enumerate(ids) if pid not in have
        ]
        FinanceAuditLog.objects.bulk_create(new, batch_size=500)
        self._say('finance audit rows', len(new), AUDIT_ROWS)

    def _announcements(self, term, sender):
        from communications.models import Announcement

        prefix = f'[seed {self.tag}]'
        have = set(Announcement.objects.filter(title__startswith=prefix).values_list('title', flat=True))
        new = [
            Announcement(
                title=f'{prefix} Notice {i:03d}', body='Seeded announcement for paging checks.',
                audience='school', term=term, channels='portal', sent_by=sender,
            )
            for i in range(ANNOUNCEMENTS) if f'{prefix} Notice {i:03d}' not in have
        ]
        Announcement.objects.bulk_create(new, batch_size=500)
        self._say('announcements', len(new), ANNOUNCEMENTS)

    def _transcript_requests(self, students):
        from assessment.models import TranscriptRequest

        prefix = f'Seed {self.tag} request'
        have = set(TranscriptRequest.objects.filter(purpose__startswith=prefix).values_list('purpose', flat=True))
        new = [
            TranscriptRequest(student=students[i], purpose=f'{prefix} {i:03d}')
            for i in range(min(TRANSCRIPT_REQUESTS, len(students)))
            if f'{prefix} {i:03d}' not in have
        ]
        TranscriptRequest.objects.bulk_create(new, batch_size=500)
        self._say('transcript requests', len(new), TRANSCRIPT_REQUESTS)
