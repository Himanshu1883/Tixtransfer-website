from rest_framework import serializers

from api.models import Tournament
from api.serializers.localized import LocalizedModelSerializer


class TournamentListSerializer(LocalizedModelSerializer):
    translation_object_type = 'api.tournament'
    category_id = serializers.IntegerField(read_only=True)
    slug = serializers.SerializerMethodField()
    href = serializers.SerializerMethodField()
    href_catalog = serializers.SerializerMethodField()
    bg_image = serializers.SerializerMethodField()
    storefront_href = serializers.SerializerMethodField()

    def get_slug(self, obj: Tournament) -> str:
        from cms.pages.tournament_slug import tournament_page_slug

        return tournament_page_slug(obj)

    def get_href(self, obj: Tournament) -> str:
        from cms.pages.tournament_slug import tournament_public_href

        return tournament_public_href(obj, self.get_slug(obj))

    def get_href_catalog(self, obj: Tournament) -> str:
        from cms.pages.tournament_slug import tournament_catalog_href

        return tournament_catalog_href(obj, self.get_slug(obj))

    def get_storefront_href(self, obj: Tournament) -> str:
        from cms.pages.entity_storefront_href import resolve_tournament_storefront_href

        return resolve_tournament_storefront_href(obj, slug=self.get_slug(obj))

    def get_bg_image(self, obj: Tournament) -> str:
        from cms.catalog.tournament_cards import tournament_bg_image

        return tournament_bg_image(obj)

    class Meta:
        model = Tournament
        fields = (
            'tournament_id',
            'tournament_name',
            'tournament_image',
            'bg_image',
            'accent_color',
            'category_id',
            'category_name',
            'parent_category_name',
            'category_group_id',
            'total_match',
            'storefront_href',
            'slug',
            'href',
            'href_catalog',
        )
        read_only_fields = fields


class TournamentDetailSerializer(LocalizedModelSerializer):
    translation_object_type = 'api.tournament'
    category_id = serializers.IntegerField(read_only=True)
    slug = serializers.SerializerMethodField()
    href = serializers.SerializerMethodField()
    href_catalog = serializers.SerializerMethodField()
    bg_image = serializers.SerializerMethodField()
    storefront_href = serializers.SerializerMethodField()

    def get_slug(self, obj: Tournament) -> str:
        from cms.pages.tournament_slug import tournament_page_slug

        return tournament_page_slug(obj)

    def get_href(self, obj: Tournament) -> str:
        from cms.pages.tournament_slug import tournament_public_href

        return tournament_public_href(obj, self.get_slug(obj))

    def get_href_catalog(self, obj: Tournament) -> str:
        from cms.pages.tournament_slug import tournament_catalog_href

        return tournament_catalog_href(obj, self.get_slug(obj))

    def get_storefront_href(self, obj: Tournament) -> str:
        from cms.pages.entity_storefront_href import resolve_tournament_storefront_href

        return resolve_tournament_storefront_href(obj, slug=self.get_slug(obj))

    def get_bg_image(self, obj: Tournament) -> str:
        from cms.catalog.tournament_cards import tournament_bg_image

        return tournament_bg_image(obj)

    class Meta:
        model = Tournament
        fields = (
            'tournament_id',
            'category_id',
            'category_group_id',
            'category_name',
            'parent_category_name',
            'tournament_name',
            'tournament_image',
            'bg_image',
            'accent_color',
            'total_match',
            'synced_at',
            'storefront_href',
            'slug',
            'href',
            'href_catalog',
        )
        read_only_fields = fields
