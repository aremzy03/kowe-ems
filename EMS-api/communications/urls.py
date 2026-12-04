from django.urls import include, path
from rest_framework.routers import DefaultRouter

from communications.announcements import (
    AnnouncementDetailView,
    AnnouncementListView,
    MyAnnouncementsView,
)
from communications.parent_invite_views import (
    ParentInviteListView,
    ParentInvitePreviewView,
    ParentInviteResendView,
    ParentInviteSendView,
    ParentInviteSlipsView,
    ParentInviteSummaryView,
)
from communications.views import NotificationLogViewSet

router = DefaultRouter()
router.register(
    'notifications',
    NotificationLogViewSet,
    basename='notification-log',
)

urlpatterns = [
    path('announcements/', AnnouncementListView.as_view(), name='announcement-list'),
    path(
        'announcements/<uuid:pk>/',
        AnnouncementDetailView.as_view(),
        name='announcement-detail',
    ),
    path('my-announcements/', MyAnnouncementsView.as_view(), name='my-announcements'),
    path('parent-invites/', ParentInviteListView.as_view(), name='parent-invite-list'),
    path('parent-invites/summary/', ParentInviteSummaryView.as_view(), name='parent-invite-summary'),
    path('parent-invites/preview/', ParentInvitePreviewView.as_view(), name='parent-invite-preview'),
    path('parent-invites/send/', ParentInviteSendView.as_view(), name='parent-invite-send'),
    path('parent-invites/slips.pdf', ParentInviteSlipsView.as_view(), name='parent-invite-slips'),
    path(
        'parent-invites/<uuid:batch>/resend/',
        ParentInviteResendView.as_view(),
        name='parent-invite-resend',
    ),
    path('', include(router.urls)),
]
