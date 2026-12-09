from rest_framework import serializers

from api.models import Category, Performer, Venue
from api.serializers.localized import LocalizedModelSerializer


class CategoryChildSerializer(LocalizedModelSerializer):
    translation_object_type = 'api.category'
    bg_image = serializers.SerializerMethodField()

    def get_bg_image(self, obj: Category) -> str:
        from cms.catalog.catalog_entity_bg import category_bg_image

        return category_bg_image(obj)

    class Meta:
        model = Category
        fields = ('id', 'name', 'slug', 'encrypted_id', 'external_id', 'bg_image')


class CategorySerializer(LocalizedModelSerializer):
    translation_object_type = 'api.category'
    children = CategoryChildSerializer(many=True, read_only=True)
    parent_name = serializers.CharField(source='parent.name', read_only=True)
    bg_image = serializers.SerializerMethodField()

    def get_bg_image(self, obj: Category) -> str:
        from cms.catalog.catalog_entity_bg import category_bg_image

        return category_bg_image(obj)

    class Meta:
        model = Category
        fields = (
            'id',
            'name',
            'slug',
            'parent',
            'parent_name',
            'encrypted_id',
            'external_id',
            'source_numeric_id',
            'bg_image',
            'children',
            'synced_at',
        )
        read_only_fields = fields


class VenueSerializer(LocalizedModelSerializer):
    translation_object_type = 'api.venue'
    class Meta:
        model = Venue
        fields = ('venue_id', 'name', 'image', 'bg_image', 'city_name', 'country_name', 'address', 'country_code', 'postal_code', 'timezone', 'latitude', 'longitude', 'capacity', 'synced_at')
        read_only_fields = fields


class PerformerSerializer(LocalizedModelSerializer):
    translation_object_type = 'api.performer'
    bg_image = serializers.SerializerMethodField()

    def get_bg_image(self, obj: Performer) -> str:
        from cms.catalog.catalog_entity_bg import performer_bg_image

        return performer_bg_image(obj)

    class Meta:
        model = Performer
        fields = ('performer_id', 'name', 'image', 'bg_image', 'schema_type', 'categories', 'synced_at')
        read_only_fields = fields
