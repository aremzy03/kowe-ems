from django.urls import path

from platform_admin.lookup_views import SchoolLookupView

urlpatterns = [
    path('lookup/', SchoolLookupView.as_view(), name='school-lookup'),
]
