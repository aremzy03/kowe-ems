"""Stored report cards are served on download and kept current."""

from unittest import mock

from django.contrib.auth import get_user_model
from django_otp.plugins.otp_totp.models import TOTPDevice
from rest_framework import status
from rest_framework.test import APIClient

from academics.models import ActivityLog, Guardian, Session, StudentGuardianLink, Term
from assessment.models import TermResultSummary
from assessment.report_cards import REPORT_CARD_TEMPLATE_VERSION, update_term_result_remarks
from documents import storage
from documents.models import StoredDocument
from documents.services import current_document, regenerate_current_term_report_cards
from documents.tasks import generate_report_cards
from documents.test_report_cards import DELAY, ReportCardFixture
from memberships.models import SchoolMembership
from platform_admin.testing import set_tenant_slug

User = get_user_model()
REPORT_URL = '/api/assessment/report-cards/'
REGENERATE_URL = '/api/assessment/report-cards/regenerate/'
REPORT_CARD = StoredDocument.Kind.REPORT_CARD
VIEW_RENDER = 'assessment.views.render_report_card_pdf'


class ReportCardServingTests(ReportCardFixture):
    def setUp(self):
        super().setUp()
        self.admin = self._user('admin', SchoolMembership.Role.ADMIN, totp=True)
        self.bursar = self._user('bursar', SchoolMembership.Role.BURSAR, totp=True)
        self.teacher = self._user('teacher', SchoolMembership.Role.TEACHER)
        self.parent = self._user('parent', SchoolMembership.Role.PARENT)
        guardian = Guardian.objects.create(user=self.parent, full_name='Parent', phone_number='08031111111')
        StudentGuardianLink.objects.create(student=self.students[0], guardian=guardian, is_primary_contact=True)
        self.api = APIClient()
        set_tenant_slug(self.api, self.tenant)
        self.summary = self.summaries[0]

    def _user(self, prefix, role, totp=False):
        user = User.objects.create_user(email=f'{prefix}@example.com', password='pass12345', first_name=prefix)
        SchoolMembership.objects.create(user=user, role=role, is_active=True)
        if totp:
            TOTPDevice.objects.create(user=user, name='test', confirmed=True)
        return user

    def _download(self, user, student=None):
        self.api.force_authenticate(user=user)
        student = student or self.students[0]
        return self.api.get(REPORT_URL, {'student': str(student.pk), 'term': str(self.term.pk)})

    def _generate(self):
        generate_report_cards.apply(args=(self._ids(), self.tenant.schema_name))

    def _current(self, summary=None, version=REPORT_CARD_TEMPLATE_VERSION):
        return current_document(REPORT_CARD, (summary or self.summary).pk, version)

    # --- serving ------------------------------------------------------------

    def test_parent_download_is_served_from_storage_without_rendering(self):
        self._publish_without_tasks()
        self._generate()
        stored = storage.read_bytes(self._current().storage_key)
        with mock.patch(VIEW_RENDER) as render:
            response = self._download(self.parent)
        render.assert_not_called()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.content, stored)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('attachment; filename="report-card-ADM-0-', response['Content-Disposition'])
        self.assertEqual(response['Content-Length'], str(len(stored)))

    def test_a_missing_card_is_rendered_live_and_stored(self):
        self._publish_without_tasks()
        self.assertIsNone(self._current())
        response = self._download(self.parent)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        doc = self._current()
        self.assertIsNotNone(doc)
        self.assertEqual(doc.created_by, self.parent)
        self.assertEqual(storage.read_bytes(doc.storage_key), response.content)
        with mock.patch(VIEW_RENDER) as render:
            self.assertEqual(self._download(self.parent).content, response.content)
        render.assert_not_called()

    def test_a_template_version_bump_renders_again_and_stores_a_new_version(self):
        self._publish_without_tasks()
        self._generate()
        bumped = str(int(REPORT_CARD_TEMPLATE_VERSION) + 1)
        with mock.patch('assessment.views.REPORT_CARD_TEMPLATE_VERSION', bumped), \
                mock.patch('assessment.report_cards.REPORT_CARD_TEMPLATE_VERSION', bumped):
            self.assertEqual(self._download(self.parent).status_code, status.HTTP_200_OK)
        doc = self._current(version=bumped)
        self.assertEqual((doc.version, doc.template_version), (2, bumped))

    def test_a_storage_read_failure_falls_back_to_a_live_render(self):
        self._publish_without_tasks()
        self._generate()
        with mock.patch('documents.services.storage.read_bytes', side_effect=OSError('R2 down')), \
                self.assertLogs('assessment.views', level='ERROR'):
            response = self._download(self.parent)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.content.startswith(b'%PDF'))

    def test_a_storage_write_failure_still_returns_the_pdf(self):
        self._publish_without_tasks()
        with mock.patch('documents.services.storage.save_bytes', side_effect=OSError('R2 down')), \
                self.assertLogs('assessment.views', level='ERROR'):
            response = self._download(self.parent)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(self._current())

    def test_unpublished_previews_are_never_stored(self):
        response = self._download(self.admin)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(StoredDocument.objects.exists())

    def test_parents_still_cannot_download_unpublished_cards(self):
        response = self._download(self.parent)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(StoredDocument.objects.exists())

    def test_permission_checks_run_before_any_storage_read(self):
        self._publish_without_tasks()
        self._generate()
        with mock.patch('documents.services.storage.read_bytes') as read:
            # Parent of students[0] only: students[1] is not theirs.
            response = self._download(self.parent, self.students[1])
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, getattr(response, "data", None))
        read.assert_not_called()

    # --- keeping cards current -------------------------------------------

    def test_a_remark_change_on_a_published_result_queues_regeneration(self):
        self._publish_without_tasks()
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                update_term_result_remarks(student=self.students[0], term=self.term, admin_remark='Well done')
        self.assertEqual(delay.call_args.args, ([str(self.summary.pk)], self.tenant.schema_name))

    def test_a_remark_change_before_publishing_queues_nothing(self):
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                update_term_result_remarks(student=self.students[0], term=self.term, admin_remark='Draft')
        delay.assert_not_called()

    def test_a_remark_change_produces_a_new_stored_card(self):
        self._publish_without_tasks()
        self._generate()
        first = self._current()
        update_term_result_remarks(student=self.students[0], term=self.term, admin_remark='A new remark')
        self._generate()
        second = self._current()
        self.assertEqual(second.version, first.version + 1)
        self.assertNotEqual(second.sha256, first.sha256)

    def test_current_term_regeneration_covers_published_cards_of_the_active_term_only(self):
        self._publish_without_tasks()
        old_session = Session.objects.create(
            name='2025/2026', start_date='2025-09-01', end_date='2026-07-31', is_active=False,
        )
        old_term = Term.objects.create(
            session=old_session, name=Term.Name.THIRD, start_date='2026-04-20', end_date='2026-07-24',
        )
        old = TermResultSummary.objects.create(
            student=self.students[0], term=old_term, overall_average='70.00', is_published=True,
        )
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(regenerate_current_term_report_cards(), 2)
        queued = delay.call_args.args[0]
        self.assertEqual(sorted(queued), sorted(self._ids()))
        self.assertNotIn(str(old.pk), queued)

    # --- regenerate endpoint ---------------------------------------------

    def _regenerate(self, user):
        self.api.force_authenticate(user=user)
        return self.api.post(
            REGENERATE_URL,
            {'class_level': str(self.class_level.pk), 'arm': str(self.arm.pk), 'term': str(self.term.pk)},
            format='json',
        )

    def test_admin_regenerates_a_published_class(self):
        self._publish_without_tasks()
        with mock.patch(DELAY) as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self._regenerate(self.admin)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['queued'], 2)
        self.assertEqual(sorted(delay.call_args.args[0]), sorted(self._ids()))
        log = ActivityLog.objects.get(action=ActivityLog.Action.REPORT_CARDS_REGENERATED)
        self.assertEqual((log.actor, log.details['students']), (self.admin, 2))

    def test_only_admins_may_regenerate(self):
        self._publish_without_tasks()
        for user in (self.teacher, self.bursar, self.parent):
            with self.subTest(user=user.email):
                self.assertEqual(self._regenerate(user).status_code, status.HTTP_403_FORBIDDEN)

    def test_an_unpublished_class_cannot_be_regenerated(self):
        with mock.patch(DELAY) as delay:
            response = self._regenerate(self.admin)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        delay.assert_not_called()
        self.assertFalse(ActivityLog.objects.exists())
