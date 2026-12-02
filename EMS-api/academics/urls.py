from django.urls import include, path
from rest_framework.routers import DefaultRouter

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
    path('', include(router.urls)),
]
