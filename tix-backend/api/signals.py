from __future__ import annotations

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from api.event_performers import after_performer_saved
from api.models import Category, City, Country, Event, Performer, Tournament, Venue
from cms.cache_invalidation import invalidate_public_cms_cache


@receiver(post_save, sender=Performer)
def performer_post_save(sender, instance: Performer, **kwargs) -> None:
    if not kwargs.get("raw"):
        after_performer_saved(instance)


def _event_post_save(sender, instance: Event, **kwargs) -> None:
    from api.services.event_listing_price import invalidate_event_card_price_cache

    invalidate_event_card_price_cache(instance.event_id)


for _catalog_model in (Category, Event, Venue, City, Country, Performer, Tournament):
    post_save.connect(invalidate_public_cms_cache, sender=_catalog_model)
    post_delete.connect(invalidate_public_cms_cache, sender=_catalog_model)

post_save.connect(_event_post_save, sender=Event)
