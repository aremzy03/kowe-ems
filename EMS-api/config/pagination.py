"""Default list pagination (audit M-10)."""

from django.conf import settings
from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """
    ``{count, next, previous, results}``. ``?page_size=`` up to the max.

    The page size is generous so existing screens that read only
    ``results`` keep working for normal school sizes; the cap stops a
    single request from dumping an unbounded table.
    """

    page_size = getattr(settings, 'API_PAGE_SIZE', 200)
    page_size_query_param = 'page_size'
    max_page_size = getattr(settings, 'API_MAX_PAGE_SIZE', 1000)


def paginate_list(request, queryset, serializer_class, *, view=None, context=None):
    """
    Paginate a hand-written APIView list with the same shape as ViewSets.
    """
    paginator = StandardPagination()
    page = paginator.paginate_queryset(queryset, request, view=view)
    data = serializer_class(page, many=True, context=context or {}).data
    return paginator.get_paginated_response(data)
