from django.urls import path

from platform_admin.lookup_views import SchoolLookupView, SchoolSearchView

urlpatterns = [
    path('lookup/', SchoolLookupView.as_view(), name='school-lookup'),
    path('search/', SchoolSearchView.as_view(), name='school-search'),
]
