from django.contrib import admin

from assessment.models import (
    AssessmentComponent,
    AuditLog,
    GradeBand,
    IssuedTranscript,
    MarksReady,
    Score,
    TermResult,
    TermResultSummary,
    TranscriptRequest,
)


@admin.register(AssessmentComponent)
class AssessmentComponentAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'subject',
        'class_level',
        'term',
        'weight_percentage',
        'max_score',
        'created_at',
    )
    list_filter = ('term', 'class_level', 'subject')
    search_fields = ('name', 'subject__name', 'subject__code')
    readonly_fields = ('id', 'created_at')


@admin.register(Score)
class ScoreAdmin(admin.ModelAdmin):
    list_display = (
        'student',
        'assessment_component',
        'score',
        'entered_by',
        'updated_at',
    )
    list_filter = (
        'assessment_component__term',
        'assessment_component__subject',
        'assessment_component__class_level',
    )
    search_fields = (
        'student__first_name',
        'student__last_name',
        'student__admission_number',
        'assessment_component__name',
    )
    readonly_fields = ('id', 'updated_at')
    raw_id_fields = ('student', 'assessment_component', 'entered_by')


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        'timestamp',
        'student',
        'assessment_component',
        'old_value',
        'new_value',
        'changed_by',
    )
    list_filter = ('timestamp', 'assessment_component__subject')
    search_fields = (
        'student__first_name',
        'student__last_name',
        'student__admission_number',
        'changed_by__email',
    )
    readonly_fields = (
        'id',
        'student',
        'assessment_component',
        'old_value',
        'new_value',
        'changed_by',
        'timestamp',
    )


@admin.register(TermResult)
class TermResultAdmin(admin.ModelAdmin):
    list_display = (
        'student',
        'subject',
        'term',
        'computed_score',
        'computed_at',
    )
    list_filter = ('term', 'subject')
    search_fields = (
        'student__first_name',
        'student__last_name',
        'student__admission_number',
        'subject__name',
        'subject__code',
    )
    readonly_fields = ('id', 'computed_at')
    raw_id_fields = ('student', 'subject', 'term')


@admin.register(TermResultSummary)
class TermResultSummaryAdmin(admin.ModelAdmin):
    list_display = (
        'student',
        'term',
        'overall_average',
        'class_position',
        'is_published',
        'published_at',
        'computed_at',
    )
    list_filter = ('term', 'is_published')
    search_fields = (
        'student__first_name',
        'student__last_name',
        'student__admission_number',
    )
    readonly_fields = ('id', 'computed_at', 'is_published', 'published_at')
    raw_id_fields = ('student', 'term')


@admin.register(MarksReady)
class MarksReadyAdmin(admin.ModelAdmin):
    list_display = ('subject', 'class_level', 'arm', 'term', 'marked_by', 'marked_at')
    list_filter = ('term', 'class_level')
    readonly_fields = ('id',)
    raw_id_fields = ('subject', 'class_level', 'arm', 'term', 'marked_by')


@admin.register(GradeBand)
class GradeBandAdmin(admin.ModelAdmin):
    list_display = ('grade', 'min_score', 'remark')
    readonly_fields = ('id',)


@admin.register(TranscriptRequest)
class TranscriptRequestAdmin(admin.ModelAdmin):
    list_display = ('student', 'purpose', 'status', 'created_at', 'decided_at')
    list_filter = ('status',)
    readonly_fields = ('id', 'created_at')


@admin.register(IssuedTranscript)
class IssuedTranscriptAdmin(admin.ModelAdmin):
    list_display = ('code', 'student', 'sessions_covered', 'issued_at', 'revoked_at')
    search_fields = ('code', 'student__admission_number', 'student__last_name')
    readonly_fields = ('id', 'code', 'data', 'issued_at')
