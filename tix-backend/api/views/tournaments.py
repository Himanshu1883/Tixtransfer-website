from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import mixins, viewsets
from rest_framework.filters import OrderingFilter
from rest_framework.permissions import AllowAny

from api.serializers.localized import LocaleContextMixin
from api.filters import TournamentFilterSet
from api.models import Tournament
from api.pagination import StandardPagination
from api.serializers import TournamentDetailSerializer, TournamentListSerializer
from cms.pages.tournament_slug import resolve_tournament


class TournamentViewSet(
    LocaleContextMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    translation_object_type = 'api.tournament'
    """
    Query params:-
    category_group_id, category_name, search, ordering, page, per_page
    """

    queryset = Tournament.objects.select_related('category').all()
    lookup_field = 'tournament_id'
    permission_classes = [AllowAny]
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_class = TournamentFilterSet
    ordering_fields = (
        'tournament_name',
        'category_name',
        'total_match',
        'synced_at',
    )
    ordering = ('category_name', 'tournament_name')

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return TournamentDetailSerializer
        return TournamentListSerializer

    def get_object(self):
        lookup_url_kwarg = self.lookup_url_kwarg or self.lookup_field or 'pk'
        lookup = self.kwargs.get(lookup_url_kwarg)
        tournament = resolve_tournament(str(lookup))
        if tournament is None:
            return super().get_object()
        self.check_object_permissions(self.request, tournament)
        return tournament
