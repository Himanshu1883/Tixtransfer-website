from django.conf import settings
from django.core.checks import Error, Tags, register


@register(Tags.caches, deploy=True)
def check_shared_cache(app_configs, **kwargs):
    if not settings.STOREFRONT_SHARED_CACHE_REQUIRED:
        return []
    errors = []
    if not settings.STOREFRONT_REDIS_URL:
        errors.append(Error('Production storefront requires STOREFRONT_REDIS_URL.', id='storefront.E001'))
    if not settings.STOREFRONT_REVALIDATE_URL or len(settings.STOREFRONT_REVALIDATE_SECRET) < 32:
        errors.append(Error('Configure the signed storefront invalidation URL and a secret of at least 32 characters.', id='storefront.E002'))
    return errors
