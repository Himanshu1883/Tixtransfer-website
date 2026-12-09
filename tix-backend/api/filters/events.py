import django_filters

from api.models import Event
from api.services.search import event_search_q


class EventFilterSet(django_filters.FilterSet):
    tournament_id = django_filters.CharFilter(field_name='tournament_id_external', lookup_expr='exact')
    category_id = django_filters.NumberFilter(field_name='category_id')
    parent_category_id = django_filters.NumberFilter(field_name='category__parent_id')
    venue_id = django_filters.CharFilter(field_name='venue_id')
    stadium_id = django_filters.CharFilter(field_name='stadium_id', lookup_expr='exact')
    event_type = django_filters.CharFilter(field_name='event_type', lookup_expr='iexact')
    category_name = django_filters.CharFilter(field_name='category_name', lookup_expr='icontains')
    subcategory_name = django_filters.CharFilter(field_name='subcategory_name', lookup_expr='icontains')
    tournament_name = django_filters.CharFilter(field_name='tournament_name', lookup_expr='icontains')
    country_name = django_filters.CharFilter(field_name='country_name', lookup_expr='icontains')
    city_name = django_filters.CharFilter(field_name='city_name', lookup_expr='icontains')
    match_date_after = django_filters.DateTimeFilter(field_name='match_date', lookup_expr='gte')
    match_date_before = django_filters.DateTimeFilter(field_name='match_date', lookup_expr='lte')
    search = django_filters.CharFilter(method='filter_search')
    tickets_available = django_filters.ChoiceFilter(
        choices=[('1', 'Available tickets'), ('true', 'Available tickets'),
                 ('0', 'All events'), ('false', 'All events')], method='filter_tickets_available')

    def filter_tickets_available(self, queryset, name, value):
        if value in ('1', 'true'):
            from api.services.ticket_availability import events_with_tickets
            return events_with_tickets(queryset)
        return queryset

    class Meta:
        model = Event
        fields = []

    def filter_search(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(event_search_q(value))


class CmsEventFilterSet(EventFilterSet):
    """All-events CMS controls; combined before counting and pagination."""
    date_from = django_filters.DateFilter(method='filter_start_date')
    date_to = django_filters.DateFilter(method='filter_start_date')
    city = django_filters.CharFilter(field_name='city_name', lookup_expr='iexact')
    country = django_filters.CharFilter(field_name='country_name', lookup_expr='iexact')
    location = django_filters.CharFilter(method='filter_location')
    team = django_filters.CharFilter(method='filter_team')
    team_id = django_filters.CharFilter(method='filter_team_id')

    def filter_start_date(self, queryset, name, value):
        # Callers may provide a catalogue queryset without lifecycle annotations.
        from django.db.models.functions import Coalesce
        if 'lifecycle_start' not in queryset.query.annotations:
            queryset = queryset.annotate(lifecycle_start=Coalesce('seo_lifecycle__start', 'match_date'))
        lookup = 'gte' if name == 'date_from' else 'lte'
        return queryset.filter(**{f'lifecycle_start__date__{lookup}': value})

    def filter_location(self, queryset, name, value):
        from django.db.models import Q
        return queryset.filter(Q(city_name__icontains=value) | Q(country_name__icontains=value) | Q(stadium_name__icontains=value))

    def filter_team(self, queryset, name, value):
        from django.db.models import Q
        return queryset.filter(Q(team_name_a__icontains=value) | Q(team_name_b__icontains=value))

    def filter_team_id(self, queryset, name, value):
        from django.db.models import Q
        return queryset.filter(Q(team_id_a=value) | Q(team_id_b=value))
