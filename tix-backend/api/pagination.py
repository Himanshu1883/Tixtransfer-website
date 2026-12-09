from django.core.paginator import Paginator
from django.utils.functional import cached_property
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from cms.locale import DEFAULT_LOCALE, text_direction


class StandardPagination(PageNumberPagination):
    """Paginated list responses with a stable envelope for clients."""

    page_size = 20
    page_size_query_param = 'per_page'
    max_page_size = 100
    page_query_param = 'page'

    def get_paginated_response(self, data):
        locale = getattr(self.request, 'locale', DEFAULT_LOCALE)
        return Response(
            {
                'data': data,
                'meta': {
                    'current_page': self.page.number,
                    'last_page': self.page.paginator.num_pages,
                    'per_page': self.get_page_size(self.request),
                    'total': self.page.paginator.count,
                    'locale': locale,
                    'direction': text_direction(locale),
                },
                'links': {
                    'next': self.get_next_link(),
                    'previous': self.get_previous_link(),
                },
            }
        )


class FilterCountPaginator(Paginator):
    """Exact count cached for 30 seconds, shared across offsets and ordering."""
    @cached_property
    def count(self):
        import hashlib
        from django.core.cache import cache
        from cms.public_cache import cache_version
        from django.core.exceptions import EmptyResultSet
        if not hasattr(self.object_list, 'query'):
            return len(self.object_list)
        query = self.object_list.order_by()
        try:
            sql, params = query.query.sql_with_params()
        except EmptyResultSet:
            return 0
        identity = repr((query.db, sql, params)).encode()
        key = f'api:count:v{cache_version()}:{hashlib.sha256(identity).hexdigest()}'
        count = cache.get(key)
        if count is None:
            count = query.count()
            cache.set(key, count, 30)
        return count


StandardPagination.django_paginator_class = FilterCountPaginator


from rest_framework.pagination import CursorPagination


class EventCursorPagination(CursorPagination):
    # Unique immutable primary key avoids ambiguous/null date cursors.
    ordering = 'event_id'
    page_size = 20
    page_size_query_param = 'per_page'
    max_page_size = 100

    def get_ordering(self, request, queryset, view):
        return (self.ordering,)

    def get_paginated_response(self, data):
        locale = getattr(self.request, 'locale', DEFAULT_LOCALE)
        return Response({'data': data, 'meta': {
            'current_page': None, 'last_page': None, 'total': None,
            'per_page': self.page_size, 'locale': locale,
            'direction': text_direction(locale),
        }, 'links': {'next': self.get_next_link(), 'previous': self.get_previous_link()}})
