"""Shared sitemap exclusions for the public feed and admin publishing workspace."""
from urllib.parse import urlsplit
from cms.seo import absolute_url, localized_storefront_url, site_url
from cms.seo_routes import is_private_path, normalize_path


def sitemap_eligibility(page, config, path, redirects=(), *, event_lookup=None):
    canonical = absolute_url(config['canonical_url']) or absolute_url(path, site_url()) if path else ''
    if not page.is_published:
        return 'draft', canonical
    if not path or is_private_path(path) or '/event/' in path:
        return 'unrouted', canonical
    if normalize_path(path) == '/teams':
        return 'excluded', canonical
    if not config['include_in_sitemap']:
        return 'excluded', canonical
    from cms.seo import same_storefront_host
    if not same_storefront_host(canonical, site_url()):
        return 'external', canonical
    if urlsplit(canonical).query or urlsplit(canonical).fragment:
        return 'excluded', canonical
    if normalize_path(canonical) != normalize_path(path):
        return 'excluded', canonical
    if normalize_path(canonical) in redirects:
        return 'redirect', canonical
    if not page.search_index_approved or not config['index']:
        return 'noindex', canonical
    if (page.extra or {}).get('entity_kind') == 'venue':
        from cms.seo import page_config
        if not page_config(page)['include_in_sitemap']:
            return 'excluded', canonical
    from cms.event_seo import olympic_session_page
    if olympic_session_page(page, event_lookup=event_lookup) is not None:
        return 'excluded', canonical
    return 'included', localized_storefront_url(absolute_url(normalize_path(path), site_url()), 'en')


def arabic_requires_release():
    """When True, a CMS page counts as available in Arabic (Arabic sitemap URL + hreflang) only after its
    Arabic release is published. Off by default: every published, indexable page is listed in Arabic too."""
    from django.conf import settings
    return bool(getattr(settings, 'SEO_ARABIC_REQUIRES_RELEASE', False))


REASONS = {'included':'Included', 'draft':'Page is a draft', 'unrouted':'No public route',
           'noindex':'Search indexing is disabled', 'excluded':'Sitemap inclusion is disabled',
           'external':'Canonical points to another site', 'redirect':'URL redirects elsewhere'}


# SEO task 04: artists.xml lists music and show performers only. Performer.categories (filled by
# `manage.py classify_performers --apply` from each performer's events) decides: a performer is an
# artist when one of its categories sits under Music, Concert or Culture/Theatre/Arts (the same tree as
# the music pages) and it is not a sports team. Sports teams go to teams.xml; every other performer page
# (Grand Prix, tennis sessions, boxers...) goes to other_events.xml, so it stays in the sitemap.
ARTIST_GROUP, TEAM_GROUP, OTHER_GROUP = 'artists', 'teams', 'other_events'


def performer_identity(page):
    extra = page.extra or {}
    return str(extra.get('catalog_id') or extra.get('entity_id') or '')


def performer_groups(performer_ids):
    """{performer_id: 'artists' | 'teams' | 'other_events'} for the given catalogue performers."""
    from api.models import Performer
    from api.models import Category
    from cms.pages.catalogs.sports_category import category_subtree_ids
    ids = {str(pk) for pk in performer_ids if pk}
    if not ids:
        return {}
    # The music-page tree, roots included (an event filed under plain "Music" is still music).
    roots = Category.objects.filter(slug__in=['music', 'concert', 'culture-theatre-arts']).values_list('pk', flat=True)
    music = category_subtree_ids(list(roots))
    groups = {}
    for performer in Performer.objects.filter(pk__in=ids).only('performer_id', 'schema_type').prefetch_related('categories'):
        linked = {category.pk for category in performer.categories.all()}
        if performer.schema_type == 'sports_team':
            groups[performer.pk] = TEAM_GROUP
        elif linked & music or performer.schema_type == 'music_group':
            groups[performer.pk] = ARTIST_GROUP
        elif linked:
            # Filed under sports (Grand Prix, tennis, boxing…) or another non-music category.
            groups[performer.pk] = OTHER_GROUP
        else:
            # Not classified yet (no events, `classify_performers` not run): an artist page stays an
            # artist; only a positive sports/other category moves it out of artists.xml.
            groups[performer.pk] = ARTIST_GROUP
    return groups


# When two pages share a URL (an old artist page and the team page for the same club), the sitemap keeps
# the row from the group that owns that kind of page.
GROUP_RANK = {'main': 0, 'teams': 1, 'tournaments': 2, 'matches': 3, 'group_events': 4, 'stadiums': 5,
              'stadium_seatingplans': 6, 'country': 7, 'city': 8, 'blogs': 9, 'artists': 10, 'other_events': 11}


MUSIC_CATEGORY_KIND = 'music_show_category'


def music_paths():
    """Public paths of the music hub and every music/show category page (/concert-tickets, /pop-tickets…)."""
    from cms.models import SitePage
    slugs = SitePage.objects.filter(extra__entity_kind=MUSIC_CATEGORY_KIND).values_list('extra__category_slug', flat=True)
    return {'/music-and-show-tickets', '/music-tickets'} | {'/' + str(slug).strip('/') for slug in slugs if slug}


def links_to_music(page, paths):
    """The page's own breadcrumbs file it under Music & Shows or a music category (Home > Pop > …)."""
    for crumb in (page.extra or {}).get('breadcrumbs') or []:
        href = '/' + str((crumb or {}).get('href') or '').strip('/') if isinstance(crumb, dict) else ''
        if href in paths or href.startswith('/music-tickets/') or href.startswith('/music-and-show-tickets/'):
            return True
    return False


def sitemap_group(page, path, football_ids=None, performer_kinds=None, music=None):
    extra = page.extra or {}
    if extra.get('blog_id') or path.startswith('/blog/'):
        return 'blogs'
    kind = extra.get('entity_kind')
    if kind == 'venue':
        return 'stadium_seatingplans' if 'seating-plan' in path else 'stadiums'
    if kind == 'event':
        if extra.get('is_group_match') or extra.get('is_group_event'):
            return 'group_events'
        identity = str(extra.get('catalog_id') or extra.get('event_id') or '')
        return 'matches' if football_ids is None or identity in football_ids else 'other_events'
    if kind == MUSIC_CATEGORY_KIND:
        # Music sub-categories (/concert-tickets, /pop-tickets…) are listed with the artists, as on live.
        return ARTIST_GROUP
    if kind == 'artist':
        if performer_kinds is None:
            return ARTIST_GROUP
        group = performer_kinds.get(performer_identity(page))
        # A page its breadcrumbs file under a music category is an artist, whatever the catalogue says.
        if group != TEAM_GROUP and music and links_to_music(page, music):
            return ARTIST_GROUP
        # Unknown performers (no catalogue row) are not shown as artists: artist means artist only.
        return group or OTHER_GROUP
    return {'team':'teams', 'tournament':'tournaments', 'city':'city', 'country':'country'}.get(kind, 'main')
