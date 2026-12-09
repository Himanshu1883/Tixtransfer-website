from django.apps import AppConfig


class CmsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'cms'
    verbose_name = 'Site CMS'

    def ready(self) -> None:
        from cms.write_audit import install
        install()
        from django.db.models.signals import post_delete, post_save
        from cms.models import LocaleString
        from cms.catalog_name_cache import invalidate_catalog_names
        post_save.connect(invalidate_catalog_names, sender=LocaleString, weak=False, dispatch_uid='cms.catalog_names.save')
        post_delete.connect(invalidate_catalog_names, sender=LocaleString, weak=False, dispatch_uid='cms.catalog_names.delete')

        from api.models import Venue
        from cms.venue_pages import create_catalog_venue_pages
        post_save.connect(create_catalog_venue_pages, sender=Venue, weak=False, dispatch_uid='cms.venue.pages')

        from cms.cache_invalidation import invalidate_public_cms_cache
        from cms.locale import clear_locale_cache
        from cms.models import BlogPost, CmsMediaAsset, NavItem, NavMenu, PageSection, SectionItem, SiteLocale, SitePage, EditorialContributor, TrustContentBlock

        def _invalidate_locales(*_args, **_kwargs) -> None:
            clear_locale_cache()

        # Local receivers need strong references for the lifetime of the app.
        post_save.connect(_invalidate_locales, sender=SiteLocale, weak=False, dispatch_uid='cms.locale.save')
        post_delete.connect(_invalidate_locales, sender=SiteLocale, weak=False, dispatch_uid='cms.locale.delete')

        from cms.catalog.popular_competitions_sync import mirror_popular_competition_section_item_to_homepage
        from cms.catalog.popular_teams_sync import mirror_popular_team_section_item_to_homepage

        def _mirror_popular_competition_item(sender, instance, **kwargs):
            mirror_popular_competition_section_item_to_homepage(instance, deleted=False)

        def _mirror_popular_competition_item_delete(sender, instance, **kwargs):
            mirror_popular_competition_section_item_to_homepage(instance, deleted=True)

        def _mirror_popular_team_item(sender, instance, **kwargs):
            mirror_popular_team_section_item_to_homepage(instance, deleted=False)

        def _mirror_popular_team_item_delete(sender, instance, **kwargs):
            mirror_popular_team_section_item_to_homepage(instance, deleted=True)

        for model in (SitePage, PageSection, SectionItem, NavMenu, NavItem, CmsMediaAsset, BlogPost, EditorialContributor, TrustContentBlock):
            post_save.connect(invalidate_public_cms_cache, sender=model)
            post_delete.connect(invalidate_public_cms_cache, sender=model)

        post_save.connect(_mirror_popular_competition_item, sender=SectionItem, weak=False, dispatch_uid='cms.competition.save')
        post_delete.connect(_mirror_popular_competition_item_delete, sender=SectionItem, weak=False, dispatch_uid='cms.competition.delete')
        post_save.connect(_mirror_popular_team_item, sender=SectionItem, weak=False, dispatch_uid='cms.team.save')
        post_delete.connect(_mirror_popular_team_item_delete, sender=SectionItem, weak=False, dispatch_uid='cms.team.delete')
