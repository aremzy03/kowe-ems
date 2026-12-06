from django.urls import include, path
from rest_framework.routers import DefaultRouter

from assessment import transcript_views as tv
from assessment.exports import ClassResultsExportView
from assessment.grading import GradingScaleView
from assessment.teacher_tools import BulkRemarksView, MarksReadyView, MyProgressView
from assessment.views import (
    AssessmentComponentViewSet,
    AuditLogViewSet,
    BroadsheetView,
    ClassResultsStatusView,
    MyAssessmentComponentsView,
    PublishClassResultsView,
    RecomputeClassResultsView,
    ReportCardPDFView,
    ScoreViewSet,
    StudentTermResultsView,
    TermResultRemarksView,
    RegenerateReportCardsView,
    UnpublishClassResultsView,
)

router = DefaultRouter()
router.register(
    'components',
    AssessmentComponentViewSet,
    basename='assessment-component',
)
router.register('scores', ScoreViewSet, basename='score')
router.register('audit-logs', AuditLogViewSet, basename='score-audit-log')

urlpatterns = [
    path(
        'exports/class-results/',
        ClassResultsExportView.as_view(),
        name='export-class-results',
    ),
    path(
        'my-components/',
        MyAssessmentComponentsView.as_view(),
        name='my-assessment-components',
    ),
    path(
        'results/recompute/',
        RecomputeClassResultsView.as_view(),
        name='recompute-class-results',
    ),
    path(
        'results/publish/',
        PublishClassResultsView.as_view(),
        name='publish-class-results',
    ),
    path(
        'results/class/',
        ClassResultsStatusView.as_view(),
        name='class-results-status',
    ),
    path(
        'results/unpublish/',
        UnpublishClassResultsView.as_view(),
        name='unpublish-class-results',
    ),
    path(
        'results/student/',
        StudentTermResultsView.as_view(),
        name='student-term-results',
    ),
    path(
        'results/remarks/',
        TermResultRemarksView.as_view(),
        name='term-result-remarks',
    ),
    path('results/remarks/bulk/', BulkRemarksView.as_view(), name='term-result-remarks-bulk'),
    path('my-progress/', MyProgressView.as_view(), name='my-assessment-progress'),
    path('marks-ready/', MarksReadyView.as_view(), name='marks-ready'),
    path('grading-scale/', GradingScaleView.as_view(), name='grading-scale'),
    path('transcripts/requests/', tv.TranscriptRequestListView.as_view(), name='transcript-requests'),
    path('transcripts/requests/<uuid:pk>/issue/', tv.TranscriptRequestIssueView.as_view(), name='transcript-request-issue'),
    path('transcripts/requests/<uuid:pk>/decline/', tv.TranscriptRequestDeclineView.as_view(), name='transcript-request-decline'),
    path('transcripts/issue/', tv.TranscriptIssueDirectView.as_view(), name='transcript-issue'),
    path('transcripts/preview/<uuid:student_id>/', tv.TranscriptPreviewView.as_view(), name='transcript-preview'),
    path('transcripts/issued/', tv.IssuedTranscriptListView.as_view(), name='transcripts-issued'),
    path('transcripts/issued/<uuid:pk>/pdf/', tv.IssuedTranscriptPDFView.as_view(), name='transcript-pdf'),
    path('transcripts/issued/<uuid:pk>/revoke/', tv.IssuedTranscriptRevokeView.as_view(), name='transcript-revoke'),
    path('transcripts/verify/<str:code>/', tv.TranscriptVerifyView.as_view(), name='transcript-verify'),
    path(
        'broadsheet/',
        BroadsheetView.as_view(),
        name='assessment-broadsheet',
    ),
    path(
        'report-cards/regenerate/',
        RegenerateReportCardsView.as_view(),
        name='assessment-report-cards-regenerate',
    ),
    path(
        'report-cards/',
        ReportCardPDFView.as_view(),
        name='assessment-report-card-pdf',
    ),
    path('', include(router.urls)),
]
