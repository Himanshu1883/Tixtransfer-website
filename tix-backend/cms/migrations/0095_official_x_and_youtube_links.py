"""Point the footer's X and YouTube links, and the site's sameAs profile list, at the official accounts."""
from urllib.parse import urlparse

from django.db import migrations

X_URL = 'https://x.com/1BoxOfficeHQ'
YOUTUBE_URL = 'https://www.youtube.com/@1BoxOffice'


def official_url(href):
    """The official profile for a link to X/Twitter or YouTube, else ''."""
    host = (urlparse(str(href or '').strip()).hostname or '').lower().removeprefix('www.')
    if host in ('x.com', 'twitter.com', 'mobile.twitter.com'):
        return X_URL
    if host in ('youtube.com', 'm.youtube.com', 'youtu.be'):
        return YOUTUBE_URL
    return ''


def fix_links(apps, schema_editor):
    alias = schema_editor.connection.alias
    NavItem = apps.get_model('cms', 'NavItem')
    SitePage = apps.get_model('cms', 'SitePage')

    for item in NavItem.objects.using(alias).filter(menu__key='social'):
        network = str((item.extra or {}).get('network') or item.label or '').strip().lower()
        wanted = official_url(item.href) or {'x': X_URL, 'twitter': X_URL, 'youtube': YOUTUBE_URL}.get(network, '')
        if wanted and item.href != wanted:
            item.href = wanted
            item.save(update_fields=['href'])

    for page in SitePage.objects.using(alias).only('id', 'extra').iterator():
        seo = (page.extra or {}).get('seo')
        profiles = seo.get('same_as') if isinstance(seo, dict) else None
        if not isinstance(profiles, list):
            continue
        updated = list(dict.fromkeys(official_url(url) or url for url in profiles))
        if updated != profiles:
            extra = dict(page.extra)
            extra['seo'] = {**seo, 'same_as': updated}
            page.extra = extra
            page.save(update_fields=['extra'])

    try:  # Show the new links without waiting for the public cache to expire.
        from cms.public_cache import bump_public_cache
        bump_public_cache()
    except Exception:  # The cache expires on its own within minutes.
        pass


class Migration(migrations.Migration):
    dependencies = [('cms', '0094_sitepage_search_index_approved')]
    operations = [migrations.RunPython(fix_links, migrations.RunPython.noop)]
