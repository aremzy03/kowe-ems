from django.contrib import admin

from communications.models import Announcement, NotificationLog, ParentInvite


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = (
        'created_at',
        'trigger_type',
        'channel',
        'status',
        'recipient',
        'related_object_id',
        'sent_at',
    )
    list_filter = ('status', 'channel', 'trigger_type')
    search_fields = ('recipient__email', 'error_message')
    raw_id_fields = ('recipient',)
    readonly_fields = ('id', 'created_at', 'sent_at')


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ('sent_at', 'title', 'audience', 'channels', 'sent_by', 'recipient_count')
    list_filter = ('audience', 'channels')
    search_fields = ('title', 'body')
    raw_id_fields = ('sent_by', 'term', 'class_level', 'arm')
    readonly_fields = ('id', 'sent_at')


@admin.register(ParentInvite)
class ParentInviteAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'channel', 'status', 'to', 'student', 'batch', 'sent_at')
    list_filter = ('status', 'channel')
    search_fields = ('to', 'parent_name', 'student__last_name', 'student__admission_number', 'error_message')
    raw_id_fields = ('student', 'guardian', 'sent_by')
    readonly_fields = ('id', 'batch', 'created_at', 'sent_at')
