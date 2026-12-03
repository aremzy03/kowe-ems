from django.urls import include, path
from rest_framework.routers import DefaultRouter

from communications.announcements import (
    AnnouncementDetailView,
    AnnouncementListView,
    MyAnnouncementsView,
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
    path('', include(router.urls)),
]
