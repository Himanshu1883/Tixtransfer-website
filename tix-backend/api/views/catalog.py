from rest_framework import mixins, viewsets
from rest_framework.permissions import AllowAny

from api.serializers.localized import LocaleContextMixin
from api.models import Category, Performer, Venue
from api.pagination import StandardPagination
from api.serializers import CategorySerializer, PerformerSerializer, VenueSerializer


class CategoryViewSet(
    LocaleContextMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    translation_object_type = 'api.category'
    queryset = Category.objects.select_related('parent').prefetch_related('children').all()
    serializer_class = CategorySerializer
    permission_classes = [AllowAny]
    pagination_class = StandardPagination

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.request.query_params.get('parents_only') == '1':
            return queryset.filter(parent__isnull=True)
        parent_id = self.request.query_params.get('parent')
        if parent_id:
            return queryset.filter(parent_id=parent_id)
        return queryset


class VenueViewSet(
    LocaleContextMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    translation_object_type = 'api.venue'
    queryset = Venue.objects.all()
    serializer_class = VenueSerializer
    lookup_field = 'venue_id'
    permission_classes = [AllowAny]
    pagination_class = StandardPagination


class PerformerViewSet(
    LocaleContextMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    translation_object_type = 'api.performer'
    queryset = Performer.objects.all()
    serializer_class = PerformerSerializer
    lookup_field = 'performer_id'
    permission_classes = [AllowAny]
    pagination_class = StandardPagination
