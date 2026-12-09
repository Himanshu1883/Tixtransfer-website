from rest_framework import serializers

from api.event_category import apply_event_category_fields_to_representation
from api.event_performers import apply_event_performer_fields_to_representation
from api.models import Event
from api.serializers.localized import LocalizedModelSerializer


class InventoryListSerializer(serializers.ListSerializer):
    """Fetch inventory once per list, including explicit cache misses."""

    def to_representation(self, data):
        from django.core.cache import cache
        rows = list(data.all() if hasattr(data, 'all') else data)
        keys = [f'event:inventory:v1:{row.event_id}' for row in rows]
        previous = self.context.get('inventory_batch')
        self.context['inventory_batch'] = cache.get_many(keys) if keys else {}
        try:
            return super().to_representation(rows)
        finally:
            if previous is None:
                self.context.pop('inventory_batch', None)
            else:
                self.context['inventory_batch'] = previous


class EventListSerializer(LocalizedModelSerializer):
    translation_object_type = 'api.event'
    tournament_id = serializers.CharField(source='tournament_id_external', read_only=True)
    category_id = serializers.IntegerField(read_only=True)
    venue_id = serializers.CharField(read_only=True)
    slug = serializers.SerializerMethodField()
    href = serializers.SerializerMethodField()
    bg_image = serializers.SerializerMethodField()

    def get_bg_image(self, obj: Event) -> str:
        from cms.catalog.event_cards import event_bg_image

        return event_bg_image(obj)

    def get_slug(self, obj: Event) -> str:
        from cms.pages.event_slug import event_page_slug

        return event_page_slug(obj)

    def get_href(self, obj: Event) -> str:
        from cms.pages.event_slug import event_public_href

        return event_public_href(obj, self.get_slug(obj))

    class Meta:
        list_serializer_class = InventoryListSerializer
        model = Event
        fields = (
            'event_id',
            'match_name',
            'team_name_a',
            'team_name_b',
            'team_image_a',
            'team_image_b',
            'bg_image',
            'match_date',
            'match_time',
            'event_type',
            'parent_category_name',
            'category_name',
            'subcategory_name',
            'category_id',
            'tournament_id',
            'tournament_name',
            'stadium_name',
            'venue_id',
            'city_name',
            'country_name',
            'price_start_from',
            'price_with_symbol',
            'currency',
            'event_date_formatted',
            'event_date_utc',
            'slug',
            'href',
        )
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data = apply_event_category_fields_to_representation(instance, data)
        data = apply_event_performer_fields_to_representation(instance, data)
        from cms.catalog.event_cards import event_seat_categories

        data['seat_categories'] = event_seat_categories(instance)
        from django.core.cache import cache
        key = f'event:inventory:v1:{instance.event_id}'
        batch = self.context.get('inventory_batch')
        inventory = batch.get(key) if batch is not None else cache.get(key)
        data['price_start_from'] = inventory['minimum_price'] if inventory else None
        data['price_with_symbol'] = inventory['price'] if inventory else ''
        data['availability'] = ('available' if inventory['available'] else 'sold_out') if inventory else 'unknown'
        from cms.event_lifecycle import apply_public_state
        return apply_public_state(instance, data, self.context.get('locale', 'en'))


class EventDetailSerializer(LocalizedModelSerializer):
    translation_object_type = 'api.event'
    tournament_id = serializers.CharField(source='tournament_id_external', read_only=True)
    category_id = serializers.IntegerField(read_only=True)
    slug = serializers.SerializerMethodField()
    href = serializers.SerializerMethodField()
    bg_image = serializers.SerializerMethodField()

    def get_bg_image(self, obj: Event) -> str:
        from cms.catalog.event_cards import event_bg_image

        return event_bg_image(obj)

    def get_slug(self, obj: Event) -> str:
        from cms.pages.event_slug import event_page_slug

        return event_page_slug(obj)

    def get_href(self, obj: Event) -> str:
        from cms.pages.event_slug import event_public_href

        return event_public_href(obj, self.get_slug(obj))

    class Meta:
        model = Event
        fields = (
            'event_id',
            'tournament_id',
            'stadium_id',
            'team_image_a',
            'team_image_b',
            'price_start_from',
            'match_name',
            'team_name_a',
            'team_name_b',
            'team_id_a',
            'team_id_b',
            'match_date',
            'match_time',
            'event_type',
            'parent_category_name',
            'category_name',
            'subcategory_name',
            'category_id',
            'tournament_name',
            'stadium_name',
            'stadium_image',
            'bg_image',
            'country_name',
            'city_name',
            'timezone',
            'additional_time',
            'timezone_name',
            'timezone_offset',
            'additional_time_value',
            'price_with_symbol',
            'icon',
            'currency',
            'event_date_formatted',
            'event_date_utc',
            'event_date_utc_formatted',
            'event_date_expiry',
            'event_date_utc_expiry',
            'synced_at',
            'slug',
            'href',
        )
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data = apply_event_category_fields_to_representation(instance, data)
        data = apply_event_performer_fields_to_representation(instance, data)
        from cms.catalog.event_cards import event_seat_categories

        request = self.context.get('request')
        if request is None or request.query_params.get('view') != 'ticket-header':
            data['seat_categories'] = event_seat_categories(instance)
        from django.core.cache import cache
        inventory = cache.get(f'event:inventory:v1:{instance.event_id}')
        data['price_start_from'] = inventory['minimum_price'] if inventory else None
        data['price_with_symbol'] = inventory['price'] if inventory else ''
        data['availability'] = ('available' if inventory['available'] else 'sold_out') if inventory else 'unknown'
        from cms.event_lifecycle import apply_public_state
        return apply_public_state(instance, data, self.context.get('locale', 'en'))
