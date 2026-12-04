"""Bulk staff import: preview checks, invites with classes, existing teachers, accept."""

from datetime import date

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIClient

from academics.models import (
    Arm,
    ClassLevel,
    ClassSubjectAssignment,
    ClassTeacherAssignment,
    Session,
    Subject,
    Term,
)
from memberships.models import MembershipAuditLog, SchoolMembership, StaffInvite
from platform_admin.testing import set_tenant_slug

User = get_user_model()
URL = '/api/memberships/invites/import/'


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class StaffImportTests(TenantTestCase):
    def setUp(self):
        super().setUp()
        connection.set_tenant(self.tenant)
        session = Session.objects.create(name='2026/2027', start_date=date(2026, 9, 1), end_date=date(2027, 7, 1))
        self.term = Term.objects.create(
            session=session, name='1st', start_date=date(2026, 9, 1), end_date=date(2026, 12, 15), is_active=True,
        )
        self.jss1 = ClassLevel.objects.create(name='JSS1')
        self.jss1a = Arm.objects.create(class_level=self.jss1, name='A')
        self.jss1b = Arm.objects.create(class_level=self.jss1, name='B')
        self.maths = Subject.objects.create(name='Mathematics', code='MTH')
        self.english = Subject.objects.create(name='English', code='ENG')

        self.admin = User.objects.create_user(email='admin-si@example.com', password='x')
        SchoolMembership.objects.create(user=self.admin, role=SchoolMembership.Role.ADMIN)
        self.teacher = User.objects.create_user(email='old.teacher@example.com', password='x')
        SchoolMembership.objects.create(user=self.teacher, role=SchoolMembership.Role.TEACHER)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.api.force_authenticate(user=self.admin)

    def post(self, text, **flags):
        return self.api.post(URL, {'text': text, **{k: str(v).lower() for k, v in flags.items()}})

    def test_preview_writes_nothing_and_reports_each_row(self):
        text = (
            'Name,Email,Role,Form class,Subjects\n'
            'Ada Obi,ada@example.com,teacher,JSS1 A,"Mathematics: JSS1 A, jss1b; ENG: JSS1 A"\n'
            'Kemi Ade,kemi@example.com,Bursar,,\n'
            'Boss,boss@example.com,admin,,\n'
            'Bad,not-an-email,teacher,JSS9 Z,Physics: JSS1 A\n'
        )
        response = self.post(text)
        self.assertEqual(response.status_code, 200, response.data)
        rows = response.data['rows']
        self.assertEqual([r['action'] for r in rows], ['invite', 'invite', 'error', 'error'])
        self.assertEqual(rows[0]['form_class'], 'JSS1 A')
        self.assertEqual(len(rows[0]['subjects']), 3)
        self.assertIn('Admins are invited one at a time', ' '.join(rows[2]['errors']))
        errors = ' '.join(rows[3]['errors'])
        self.assertIn('not a valid email', errors)
        self.assertIn('Unknown form class "JSS9 Z"', errors)
        self.assertNotIn('Physics', errors)  # unknown subjects are created, not rejected
        self.assertEqual(response.data['new_subjects'], [])  # only rows that will import count
        self.assertEqual(StaffInvite.objects.count(), 0)
        self.assertFalse(Subject.objects.filter(name='Physics').exists())

    def test_clashes_with_existing_classes_and_within_the_file(self):
        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.jss1, arm=self.jss1a, term=self.term,
        )
        text = (
            'email,role,form_class,subjects\n'
            'a@example.com,teacher,JSS1 A,\n'
            'b@example.com,teacher,,Mathematics: JSS1 B\n'
            'c@example.com,teacher,,Mathematics: JSS1 B\n'
            'd@example.com,bursar,JSS1 B,\n'
            'e@example.com,teacher,,Mathematics JSS1 B\n'
        )
        rows = self.post(text).data['rows']
        self.assertIn('already has a form teacher (old.teacher@example.com)', rows[0]['errors'][0])
        self.assertEqual(rows[1]['action'], 'invite')
        self.assertIn('also given on row 3', rows[2]['errors'][0])
        self.assertIn('Only teachers can have', rows[3]['errors'][0])
        self.assertIn('"Subject: class, class"', rows[4]['errors'][0])

    def test_apply_invites_with_held_classes_and_assigns_existing_teacher(self):
        text = (
            'name,email,role,form_class,subjects\n'
            'Ada Obi,ada@example.com,teacher,JSS1 A,Mathematics: JSS1 A\n'
            'Old Teacher,old.teacher@example.com,teacher,JSS1 B,English: JSS1 B\n'
            'Kemi Ade,kemi@example.com,bursar,,\n'
        )
        response = self.post(text, dry_run=False)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['totals']['invite'], 2)
        self.assertEqual(response.data['totals']['assign'], 1)
        self.assertEqual(len(mail.outbox), 2)

        # The existing teacher has their classes now.
        self.assertTrue(ClassTeacherAssignment.objects.filter(teacher=self.teacher, arm=self.jss1b).exists())
        self.assertTrue(
            ClassSubjectAssignment.objects.filter(teacher=self.teacher, subject=self.english, arm=self.jss1b).exists()
        )
        # Ada's classes wait on her invite, and block another import from taking them.
        invite = StaffInvite.objects.get(email='ada@example.com')
        self.assertEqual(invite.first_name, 'Ada')
        self.assertEqual(invite.pending_assignments['form_class']['arm'], str(self.jss1a.pk))
        listing = self.api.get('/api/memberships/invites/').data
        rows = listing['results'] if isinstance(listing, dict) else listing
        ada = next(r for r in rows if r['email'] == 'ada@example.com')
        self.assertEqual(ada['classes'], ['Form teacher of JSS1 A', 'Mathematics in JSS1 A'])
        again = self.post('email,role,form_class\nzed@example.com,teacher,JSS1 A\n').data['rows'][0]
        self.assertIn('held for a pending invite to ada@example.com', again['errors'][0])
        self.assertTrue(MembershipAuditLog.objects.filter(action=MembershipAuditLog.Action.STAFF_IMPORTED).exists())

        # Accepting the invite assigns the classes and uses the imported name.
        accept = APIClient()
        set_tenant_slug(accept, self.tenant)
        response = accept.post(
            '/api/memberships/invites/accept/', {'token': invite.token, 'password': 'S0me-long-pass!'},
        )
        self.assertEqual(response.status_code, 200, response.data)
        ada_user = User.objects.get(email='ada@example.com')
        self.assertEqual((ada_user.first_name, ada_user.last_name), ('Ada', 'Obi'))
        self.assertTrue(ClassTeacherAssignment.objects.filter(teacher=ada_user, arm=self.jss1a).exists())
        self.assertTrue(
            ClassSubjectAssignment.objects.filter(teacher=ada_user, subject=self.maths, arm=self.jss1a).exists()
        )

    def test_class_taken_while_invite_waits_is_skipped_on_accept(self):
        self.post('email,role,form_class\nada@example.com,teacher,JSS1 A\n', dry_run=False)
        ClassTeacherAssignment.objects.create(
            teacher=self.teacher, class_level=self.jss1, arm=self.jss1a, term=self.term,
        )
        invite = StaffInvite.objects.get(email='ada@example.com')
        accept = APIClient()
        set_tenant_slug(accept, self.tenant)
        response = accept.post(
            '/api/memberships/invites/accept/', {'token': invite.token, 'password': 'S0me-long-pass!'},
        )
        self.assertEqual(response.status_code, 200, response.data)
        log = MembershipAuditLog.objects.get(action=MembershipAuditLog.Action.INVITE_ACCEPTED)
        self.assertEqual(log.details['skipped'], ['form teacher of JSS1 A (taken)'])

    def test_errors_block_apply_unless_skipping(self):
        text = 'email,role\nok@example.com,teacher\nbad,teacher\n'
        self.assertEqual(self.post(text, dry_run=False).status_code, 400)
        self.assertEqual(StaffInvite.objects.count(), 0)
        response = self.post(text, dry_run=False, skip_invalid=True)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(list(StaffInvite.objects.values_list('email', flat=True)), ['ok@example.com'])

    def test_existing_staff_rows(self):
        bursar = User.objects.create_user(email='bursar@example.com', password='x')
        SchoolMembership.objects.create(user=bursar, role=SchoolMembership.Role.BURSAR)
        rows = self.post(
            'email,role\nbursar@example.com,teacher\nOLD.TEACHER@example.com,teacher\n'
        ).data['rows']
        self.assertIn('Already on staff as bursar', rows[0]['errors'][0])
        self.assertEqual(rows[1]['action'], 'skip')

    def test_xlsx_upload_and_template(self):
        from io import BytesIO

        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.append(['Name', 'Email', 'Role', 'Form class'])
        sheet.append(['Ada Obi', 'ada@example.com', 'Teacher', 'JSS1 A'])
        buffer = BytesIO()
        book.save(buffer)
        upload = SimpleUploadedFile('staff.xlsx', buffer.getvalue())
        response = self.api.post(URL, {'file': upload})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['rows'][0]['form_class'], 'JSS1 A')
        template = self.api.get(URL)
        self.assertEqual(template.status_code, 200)
        self.assertIn(b'form_class', template.content)

    def test_teachers_cannot_import(self):
        self.api.force_authenticate(user=self.teacher)
        self.assertEqual(self.post('email,role\nx@example.com,teacher\n').status_code, 403)

    def test_resend_keeps_the_classes(self):
        self.post('email,role,form_class\nada@example.com,teacher,JSS1 A\n', dry_run=False)
        invite = StaffInvite.objects.get(email='ada@example.com')
        mail.outbox.clear()
        response = self.api.post(f'/api/memberships/invites/{invite.pk}/resend/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(mail.outbox), 1)
        invite.refresh_from_db()
        self.assertEqual(invite.pending_assignments['form_class']['arm'], str(self.jss1a.pk))

    def test_unknown_subjects_are_created_on_import(self):
        Subject.objects.create(name='Physical Education', code='PHY')
        text = (
            'email,role,subjects\n'
            'ada@example.com,teacher,"physics: JSS1 A; Further Maths: JSS1 B"\n'
            'old.teacher@example.com,teacher,Physics: JSS1 B\n'
            'typo@example.com,teacher,Mathematic: JSS1 A\n'
        )
        preview = self.post(text).data
        self.assertEqual(
            [(s['name'], s['code']) for s in preview['new_subjects']],
            [('Physics', 'PHY2'), ('Further Maths', 'FUR')],
        )
        self.assertIn('Physics is a new subject. It will be added with the code PHY2.', preview['rows'][0]['warnings'])
        self.assertIn('Did you mean Mathematics?', preview['rows'][2]['errors'][0])
        self.assertEqual(Subject.objects.count(), 3)

        response = self.post(text, dry_run=False, skip_invalid=True)
        self.assertEqual(response.status_code, 200, response.data)
        physics = Subject.objects.get(name='Physics')
        self.assertEqual(physics.code, 'PHY2')
        self.assertTrue(Subject.objects.filter(name='Further Maths', code='FUR').exists())
        self.assertTrue(
            ClassSubjectAssignment.objects.filter(teacher=self.teacher, subject=physics, arm=self.jss1b).exists()
        )
        invite = StaffInvite.objects.get(email='ada@example.com')
        self.assertIn(
            {'subject': str(physics.pk), 'class_level': str(self.jss1.pk), 'arm': str(self.jss1a.pk)},
            invite.pending_assignments['subjects'],
        )
        self.assertFalse(Subject.objects.filter(name='Mathematic').exists())
