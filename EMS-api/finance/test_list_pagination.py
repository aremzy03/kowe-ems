"""Pagination playbook, Prompt 1: list filters, search and paged shapes."""

from datetime import date
from decimal import Decimal

from rest_framework import status

from finance.tests import FinanceInvoicingTestCase
from memberships.models import SchoolMembership, StaffInvite

ENROLLMENTS = '/api/academics/enrollments/'
MEMBERS = '/api/memberships/members/'
INVITES = '/api/memberships/invites/'
INVOICES = '/api/finance/invoices/'
ANNOUNCEMENTS = '/api/communications/announcements/'
TRANSCRIPT_REQUESTS = '/api/assessment/transcripts/requests/'
TRANSCRIPTS_ISSUED = '/api/assessment/transcripts/issued/'


class _Base(FinanceInvoicingTestCase):
    def setUp(self):
        super().setUp()
        from academics.models import Arm, Enrollment, Student, Term

        self.arm_b = Arm.objects.create(class_level=self.class_level, name='B')
        self.last_term = Term.objects.create(
            session=self.session, name=Term.Name.SECOND,
            start_date=date(2027, 1, 11), end_date=date(2027, 4, 10), is_active=False,
        )
        self.ngozi = Student.objects.create(
            first_name='Ngozi', last_name='Okafor', date_of_birth=date(2014, 1, 1),
            gender=Student.Gender.FEMALE, admission_number='KWE-777',
            admission_date=date(2026, 9, 1),
        )
        Enrollment.objects.create(
            student=self.ngozi, class_level=self.class_level, arm=self.arm_b,
            session=self.session, term=self.term, status=Enrollment.Status.WITHDRAWN,
        )
        Enrollment.objects.create(
            student=self.ngozi, class_level=self.class_level, arm=self.arm_b,
            session=self.session, term=self.last_term, status=Enrollment.Status.ACTIVE,
        )

    def get(self, url, user=None, **params):
        self.api.force_authenticate(user=user or self.admin)
        return self.api.get(url, params)


class EnrollmentFilterTests(_Base):
    def test_term_filter_narrows(self):
        response = self.get(ENROLLMENTS, term=str(self.last_term.pk))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['student'], self.ngozi.pk)

    def test_class_arm_and_status_filters(self):
        by_arm = self.get(ENROLLMENTS, term=str(self.term.pk), arm=str(self.arm_b.pk))
        self.assertEqual(by_arm.data['count'], 1)
        by_status = self.get(ENROLLMENTS, status='active', class_level=str(self.class_level.pk))
        self.assertEqual(by_status.data['count'], 4)  # 3 this term + Ngozi last term

    def test_search_matches_name_and_admission_number(self):
        self.assertEqual(self.get(ENROLLMENTS, search='okaf').data['count'], 2)
        self.assertEqual(self.get(ENROLLMENTS, search='kwe-777').data['count'], 2)
        self.assertEqual(self.get(ENROLLMENTS, search='First1').data['count'], 1)

    def test_bad_values_are_400(self):
        self.assertEqual(self.get(ENROLLMENTS, status='expelled').status_code, 400)
        self.assertEqual(self.get(ENROLLMENTS, term='not-a-uuid').status_code, 400)

    def test_pages_of_fifty_style_shape(self):
        first = self.get(ENROLLMENTS, page_size=2)
        self.assertEqual(first.data['count'], 5)
        self.assertEqual(len(first.data['results']), 2)
        self.assertIsNotNone(first.data['next'])
        # Ordered by student name: Last0, Last1, Last2, Okafor (x2).
        third = self.get(ENROLLMENTS, page_size=2, page=3)
        self.assertEqual(len(third.data['results']), 1)

    def test_teacher_still_forbidden(self):
        self.assertEqual(self.get(ENROLLMENTS, user=self.teacher).status_code, 403)


class StaffSearchTests(_Base):
    def setUp(self):
        super().setUp()
        self.teacher.first_name, self.teacher.last_name = 'Tunde', 'Bakare'
        self.teacher.save()
        StaffInvite.objects.create(email='chioma@example.com', role='teacher', first_name='Chioma')
        StaffInvite.objects.create(email='other@example.com', role='bursar')

    def test_member_search_by_name_and_email(self):
        by_name = self.get(MEMBERS, search='bakare')
        self.assertEqual([row['email'] for row in by_name.data['results']], [self.teacher.email])
        by_email = self.get(MEMBERS, search='bursar-inv@')
        self.assertEqual(by_email.data['count'], 1)
        # Role filter still applies alongside search.
        self.assertEqual(self.get(MEMBERS, search='bakare', role='admin').data['count'], 0)

    def test_invite_search_by_email_and_name(self):
        self.assertEqual(self.get(INVITES, search='chioma').data['count'], 1)
        self.assertEqual(self.get(INVITES, search='other@').data['count'], 1)
        self.assertEqual(self.get(INVITES).data['count'], 2)

    def test_members_page(self):
        response = self.get(MEMBERS, page_size=1)
        self.assertEqual(response.data['count'], 3)  # admin, bursar, teacher
        self.assertIsNotNone(response.data['next'])

    def test_bursar_still_forbidden(self):
        self.assertEqual(self.get(MEMBERS, user=self.bursar).status_code, 403)


class InvoiceFilterTests(_Base):
    def setUp(self):
        super().setUp()
        from finance.models import Invoice

        for student in self.students:
            Invoice.objects.create(
                student=student, term=self.term,
                total_amount=Decimal('1000.00'), status=Invoice.Status.UNPAID,
            )
        Invoice.objects.create(
            student=self.ngozi, term=self.last_term,
            total_amount=Decimal('2000.00'), status=Invoice.Status.UNPAID,
        )

    def test_student_filter(self):
        response = self.get(INVOICES, user=self.bursar, student=str(self.ngozi.pk))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['count'], 1)

    def test_search_by_name_and_admission_number(self):
        self.assertEqual(self.get(INVOICES, user=self.bursar, search='okafor').data['count'], 1)
        self.assertEqual(self.get(INVOICES, user=self.bursar, search='ADM-001').data['count'], 1)

    def test_bad_student_is_400(self):
        self.assertEqual(self.get(INVOICES, user=self.bursar, student='nope').status_code, 400)

    def test_term_filter_still_works(self):
        self.assertEqual(self.get(INVOICES, user=self.bursar, term=str(self.term.pk)).data['count'], 3)

    def test_parent_still_forbidden(self):
        self.assertEqual(self.get(INVOICES, user=self.parent).status_code, 403)


class AnnouncementPagingTests(_Base):
    def test_no_hundred_cap_and_newest_first(self):
        from communications.models import Announcement

        for i in range(105):
            Announcement.objects.create(
                title=f'Note {i}', body='Hello', audience='school',
                term=self.term, channels='email', sent_by=self.admin,
            )
        first = self.get(ANNOUNCEMENTS, page_size=50)
        self.assertEqual(first.status_code, status.HTTP_200_OK, first.data)
        self.assertEqual(first.data['count'], 105)
        self.assertEqual(len(first.data['results']), 50)
        last = self.get(ANNOUNCEMENTS, page_size=50, page=3)
        self.assertEqual(len(last.data['results']), 5)
        self.assertIn('delivery', first.data['results'][0])
        self.assertEqual(first.data['results'][0]['title'], 'Note 104')

    def test_teacher_still_forbidden(self):
        self.assertEqual(self.get(ANNOUNCEMENTS, user=self.teacher).status_code, 403)


class TranscriptListPagingTests(_Base):
    def test_lists_are_paged_and_scoped(self):
        from assessment.models import TranscriptRequest

        TranscriptRequest.objects.create(
            student=self.students[0], requested_by=self.parent, purpose='Visa',
        )
        TranscriptRequest.objects.create(
            student=self.students[1], requested_by=self.other_parent, purpose='School',
        )
        admin = self.get(TRANSCRIPT_REQUESTS, page_size=1)
        self.assertEqual(admin.status_code, status.HTTP_200_OK, admin.data)
        self.assertEqual(admin.data['count'], 2)
        self.assertEqual(len(admin.data['results']), 1)
        # A parent sees only their own request for their own child.
        mine = self.get(TRANSCRIPT_REQUESTS, user=self.parent)
        self.assertEqual(mine.data['count'], 1)
        issued = self.get(TRANSCRIPTS_ISSUED)
        self.assertEqual(issued.data['count'], 0)
        self.assertEqual(self.get(TRANSCRIPTS_ISSUED, student='bad').status_code, 400)
        self.assertEqual(self.get(TRANSCRIPTS_ISSUED, user=self.bursar).status_code, 403)
