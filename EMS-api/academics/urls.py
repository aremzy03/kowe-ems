from django.urls import include, path
from rest_framework.routers import DefaultRouter

from academics.school_profile import SchoolProfileImageView, SchoolProfileView
from academics.calendar import CalendarEventViewSet, TermCalendarView
from academics.export_views import StudentExportView
from academics.parent_account import MyContactView
from academics.records_deletion import RecordsDeletionView
from academics import timetable_views as tt
from academics.teacher_class import MyFormClassView
from academics.setup import SetupFinishView, SetupReopenView, SetupSkipView, SetupView
from academics.todos import AdminTodosView
from academics.views import (
    ArmViewSet,
    ClassLevelViewSet,
    ClassSubjectAssignmentViewSet,
    ClassTeacherAssignmentViewSet,
    EnrollmentViewSet,
    GuardianViewSet,
    LinkingCodeRedeemView,
    MyClassSubjectAssignmentsView,
    MyClassTeacherAssignmentsView,
    MyStudentsPlaceholderView,
    ParentStudentAccessExampleView,
    RolloverView,
    StudentImportView,
    SessionViewSet,
    StudentGuardianLinkViewSet,
    StudentViewSet,
    SubjectViewSet,
    TermViewSet,
)

router = DefaultRouter()
router.register('sessions', SessionViewSet, basename='session')
router.register('terms', TermViewSet, basename='term')
router.register('class-levels', ClassLevelViewSet, basename='class-level')
router.register('arms', ArmViewSet, basename='arm')
router.register('subjects', SubjectViewSet, basename='subject')
router.register('students', StudentViewSet, basename='student')
router.register('guardians', GuardianViewSet, basename='guardian')
router.register(
    'guardian-links',
    StudentGuardianLinkViewSet,
    basename='guardian-link',
)
router.register('enrollments', EnrollmentViewSet, basename='enrollment')
router.register('calendar-events', CalendarEventViewSet, basename='calendar-event')
router.register(
    'class-subject-assignments',
    ClassSubjectAssignmentViewSet,
    basename='class-subject-assignment',
)
router.register(
    'class-teacher-assignments',
    ClassTeacherAssignmentViewSet,
    basename='class-teacher-assignment',
)

urlpatterns = [
    path('records-deletion/', RecordsDeletionView.as_view(), name='records-deletion'),
    path('todos/', AdminTodosView.as_view(), name='admin-todos'),
    path('setup/', SetupView.as_view(), name='school-setup'),
    path('setup/skip/', SetupSkipView.as_view(), name='school-setup-skip'),
    path('setup/finish/', SetupFinishView.as_view(), name='school-setup-finish'),
    path('setup/reopen/', SetupReopenView.as_view(), name='school-setup-reopen'),
    path('calendar/', TermCalendarView.as_view(), name='term-calendar'),
    path('exports/students/', StudentExportView.as_view(), name='export-students'),
    path('school-profile/', SchoolProfileView.as_view(), name='school-profile'),
    path(
        'school-profile/logo/',
        SchoolProfileImageView.as_view(kind='logo'),
        name='school-profile-logo',
    ),
    path(
        'school-profile/signature/',
        SchoolProfileImageView.as_view(kind='signature'),
        name='school-profile-signature',
    ),
    path(
        'linking-codes/redeem/',
        LinkingCodeRedeemView.as_view(),
        name='linking-code-redeem',
    ),
    path(
        'my-students/',
        MyStudentsPlaceholderView.as_view(),
        name='my-students',
    ),
    path(
        'my-students/<uuid:student_id>/',
        ParentStudentAccessExampleView.as_view(),
        name='parent-student-detail-placeholder',
    ),
    path('rollover/', RolloverView.as_view(), name='academics-rollover'),
    # Before the router so "import" is not read as a student id.
    path('students/import/', StudentImportView.as_view(), name='student-import'),
    path(
        'my-assignments/',
        MyClassSubjectAssignmentsView.as_view(),
        name='my-assignments',
    ),
    path(
        'my-classes/',
        MyClassTeacherAssignmentsView.as_view(),
        name='my-classes',
    ),
    path('my-class/', MyFormClassView.as_view(), name='my-form-class'),
    path('my-contact/', MyContactView.as_view(), name='my-contact'),
    path('bell-schedules/', tt.BellScheduleListView.as_view(), name='bell-schedules'),
    path('bell-schedules/levels/', tt.LevelScheduleView.as_view(), name='bell-schedule-levels'),
    path('bell-schedules/<uuid:pk>/', tt.BellScheduleDetailView.as_view(), name='bell-schedule-detail'),
    path('timetable/', tt.TimetableView.as_view(), name='timetable'),
    path('timetable/cell/', tt.TimetableCellView.as_view(), name='timetable-cell'),
    path('timetable/teacher/', tt.TeacherTimetableView.as_view(), name='timetable-teacher'),
    path('timetable/teachers/', tt.TeachersOverviewView.as_view(), name='timetable-teachers'),
    path('timetable/copy/', tt.CopyTimetableView.as_view(), name='timetable-copy'),
    path('timetable/targets/', tt.TargetView.as_view(), name='timetable-targets'),
    path('timetable/pdf/', tt.TimetablePDFView.as_view(), name='timetable-pdf'),
    path('', include(router.urls)),
]
