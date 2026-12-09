from __future__ import annotations

from rest_framework import serializers
from rest_framework.response import Response

from cms.i18n import fetch_catalog_name_map, fetch_translation_map, localize_mapping
from cms.locale import DEFAULT_LOCALE, text_direction

CATALOG_LOCALIZED_FIELDS = (
    'name',
    'match_name',
    'team_name_a',
    'team_name_b',
    'parent_category_name',
    'category_name',
    'subcategory_name',
    'tournament_name',
    'stadium_name',
    'city_name',
    'country_name',
    'parent_name',
    'event_type',
    'price_with_symbol',
    'event_date_formatted',
)


class LocalizedModelSerializer(serializers.ModelSerializer):
    """Apply DB-backed LocaleString rows on catalog serializers."""

    translation_object_type: str | None = None

    def _translation_object_id(self, instance, data: dict) -> str:
        for attr in ('event_id', 'tournament_id', 'venue_id', 'performer_id', 'pk', 'id'):
            if hasattr(instance, attr):
                value = getattr(instance, attr)
                if value is not None:
                    return str(value)
            if attr in data and data[attr] is not None:
                return str(data[attr])
        return ''

    def to_representation(self, instance):
        data = super().to_representation(instance)
        locale = self.context.get('locale', DEFAULT_LOCALE)
        object_type = self.translation_object_type or self.context.get('translation_object_type')
        translations = self.context.get('translations') or {}
        object_id = self._translation_object_id(instance, data)
        return localize_mapping(
            data,
            locale,
            CATALOG_LOCALIZED_FIELDS,
            translations=translations,
            object_type=object_type,
            object_id=object_id,
            catalog_name_map=self.context.get('catalog_name_map'),
        )


class LocaleContextMixin:
    """Resolve locale and batch-load LocaleString rows for list/detail responses."""

    translation_object_type: str | None = None

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context['locale'] = getattr(self.request, 'locale', DEFAULT_LOCALE)
        context.setdefault('translations', {})
        if context['locale'] != DEFAULT_LOCALE:
            context['catalog_name_map'] = fetch_catalog_name_map(context['locale'])
        if self.translation_object_type:
            context['translation_object_type'] = self.translation_object_type
        return context

    def _profile_data(self, serializer):
        from api.profiling import timed_serialization
        return timed_serialization(lambda: serializer.data)

    def _translation_ids(self, instances) -> list[str]:
        ids: list[str] = []
        for instance in instances:
            for attr in ('event_id', 'tournament_id', 'venue_id', 'performer_id', 'pk'):
                if hasattr(instance, attr):
                    value = getattr(instance, attr)
                    if value is not None:
                        ids.append(str(value))
                        break
        return ids

    def _attach_translations(self, instances, context: dict) -> None:
        locale = context.get('locale', DEFAULT_LOCALE)
        if locale == DEFAULT_LOCALE or not self.translation_object_type:
            context['translations'] = {}
            return
        context['translations'] = fetch_translation_map(
            self.translation_object_type,
            self._translation_ids(instances),
            locale,
        )

    def _locale_meta(self, request) -> dict[str, str]:
        locale = getattr(request, 'locale', DEFAULT_LOCALE)
        return {'locale': locale, 'direction': text_direction(locale)}

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            context = self.get_serializer_context()
            self._attach_translations(page, context)
            serializer = self.get_serializer(page, many=True, context=context)
            return self.get_paginated_response(self._profile_data(serializer))
        instances = list(queryset)
        context = self.get_serializer_context()
        self._attach_translations(instances, context)
        serializer = self.get_serializer(instances, many=True, context=context)
        return Response({'data': self._profile_data(serializer), 'meta': self._locale_meta(request)})

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        context = self.get_serializer_context()
        self._attach_translations([instance], context)
        serializer = self.get_serializer(instance, context=context)
        return Response({**self._profile_data(serializer), **self._locale_meta(request)})
