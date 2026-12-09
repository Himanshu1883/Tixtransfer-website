import django_filters
from django.db.models import Q

from api.models import Tournament


class TournamentFilterSet(django_filters.FilterSet):
    category_id = django_filters.NumberFilter(field_name='category_id')
    parent_category_name = django_filters.CharFilter(
        field_name='parent_category_name', lookup_expr='icontains'
    )
    category_name = django_filters.CharFilter(field_name='category_name', lookup_expr='icontains')
    search = django_filters.CharFilter(method='filter_search')

    class Meta:
        model = Tournament
        fields = []

    def filter_search(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            Q(tournament_name__icontains=value) | Q(category_name__icontains=value)
        )
