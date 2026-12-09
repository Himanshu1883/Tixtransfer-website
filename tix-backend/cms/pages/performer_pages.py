from functools import lru_cache
from api.models import Tournament
from cms.models import SitePage
from cms.pages.music_category_pages import categories
from cms.pages.resolve import get_or_create_published_tournament_page
from cms.pages.tournament_slug import resolve_tournament


def is_music_page(page):
    extra = page.extra or {}
    if extra.get('entity_kind') == 'artist':
        catalog_id = str(extra.get('catalog_id') or extra.get('entity_id') or '')
        # Older artist imports included football clubs. A team CMS identity for
        # the same catalogue record must never be routed through music pages.
        if catalog_id and SitePage.objects.filter(extra__entity_kind='team', extra__catalog_id=catalog_id).exists():
            return False
        return True
    return extra.get('entity_kind') == 'tournament' and Tournament.objects.filter(
        pk=str(extra.get('catalog_id') or extra.get('entity_id') or ''), category__in=categories()).exists()


def is_team_slug(slug):
    """SEO task 04: a football club or national team is a team, never also an artist. Older artist
    imports created music pages for clubs under the same slug (arsenal-tickets); those must not be
    served as music pages (/music-and-show-tickets/<club>-tickets is a 404, as on live)."""
    from cms.pages.entity_catalog import find_team_catalog_row
    bare = (slug or '').strip().removesuffix('-tickets')
    if not bare:
        return False
    if SitePage.objects.filter(extra__entity_kind='team', slug__in=[bare, f'{bare}-tickets']).exists():
        return True
    return find_team_catalog_row(bare) is not None or find_team_catalog_row(f'{bare}-tickets') is not None


def published_performer_page(slug):
    from cms.catalog.music_hrefs import performer_ticket_slug
    from cms.pages.resolve import published_tournament_alias
    for candidate in dict.fromkeys([slug, performer_ticket_slug(slug)]):
        tournament = published_tournament_alias(candidate)
        if tournament is not None and not is_music_page(tournament):
            return None
    if is_team_slug(slug):
        return None
    for candidate in dict.fromkeys([performer_ticket_slug(slug), slug]):
        page = SitePage.objects.filter(slug=candidate).first()
        if page:
            return page if page.is_published and is_music_page(page) else None
    for candidate in dict.fromkeys([slug, performer_ticket_slug(slug)]):
        from cms.pages.resolve import page_by_storefront_alias
        alias = page_by_storefront_alias(SitePage.objects.all(), '/' + candidate)
        if alias and is_music_page(alias):
            return alias if alias.is_published else None
    # Catalogue performers need the same on-demand editable page as other entities.
    from cms.pages.entity_catalog import find_artist_catalog_row
    from cms.pages.factory import ensure_artist_entity_page
    row = find_artist_catalog_row(slug)
    if row:
        existing = SitePage.objects.filter(extra__catalog_id=str(row['id'])).filter(
            extra__entity_kind__in=['artist', 'team']).first()
        if existing:
            return existing if existing.is_published and is_music_page(existing) else None
        page = ensure_artist_entity_page(row['id'], row['title'], slug=row['slug'])
        return page if page.is_published and is_music_page(page) else None
    tournament = resolve_tournament(slug)
    if not tournament or not Tournament.objects.filter(pk=tournament.pk, category__in=categories()).exists():
        return None
    return get_or_create_published_tournament_page(slug)


# These are tournament-only slots, never performer content. Other slots remain
# administrator-controlled and are emitted only when they contain real content.
FOOTBALL_SECTION_KEYS = {'featured-fixtures', 'browse-teams', 'related-competitions', 'popular-competitions', 'source-reviews'}


def performer_payload(payload, page=None):
    from copy import deepcopy
    result = deepcopy(payload)
    sections = []
    for section in result.get('sections', []):
        key = (section.get('extra') or {}).get('template_key') or section.get('key')
        if (not section.get('is_visible', True) or key in FOOTBALL_SECTION_KEYS or
                ('football' in str(section.get('heading') or '').lower() and not (section.get('extra') or {}).get('reference_design'))):
            continue
        items = [item for item in section.get('items', []) if item.get('is_visible', True)]
        section['items'] = items
        extra = section.get('extra') or {}
        if page is not None and extra.get('source') == 'catalog':
            if key == 'browse-categories':
                from cms.pages.music_category_pages import category_directory_items
                section['items'] = items = category_directory_items()
            elif key == 'related-performers':
                section['items'] = items = related_performer_items(page)
        if key in {'browse-categories', 'related-performers'} and not items:
            continue
        if key not in {'hero', 'upcoming-events', 'upcoming-fixtures'} and not (str(section.get('body') or '').strip() or items or
                section.get('background_image_url') or extra.get('reference_design') or any(
                    block.get('text') or block.get('items') or block.get('rows')
                    for block in extra.get('blocks', []) if isinstance(block, dict))):
            continue
        if key == 'hero':
            from cms.storefront_design import PERFORMER_DESIGN
            presentation = extra.get('presentation')
            if isinstance(presentation, dict):
                presentation['design'] = {**PERFORMER_DESIGN, **(presentation.get('design') or {})}
        if key == 'reviews':
            extra.setdefault('navigation_label', 'Reviews')
        if (extra.get('reference_design') or {}).get('kind') == 'benefits':
            if not extra.get('navigation_label') or extra['navigation_label'] == section.get('heading'):
                extra['navigation_label'] = 'Why 1BoxOffice'
        if key in ('upcoming-events', 'upcoming-fixtures'):
            if not section.get('subheading'):
                section['subheading'] = 'Tour dates'
            options = extra.get('fixture_filter_options') or {}
            extra.setdefault('reference_filters', {
                'clear': 'Clear all', 'show': 'Show {total} events',
                'label': 'Filters', 'availability': 'Available tickets only', 'together': 'Seats together',
                'count': 'Showing {shown} of {total} events',
                'filters': [
                    {'key': 'fixture_country', 'label': 'Country', 'options': [[v, v] for v in options.get('countries', [])]},
                    {'key': 'fixture_city', 'label': 'City', 'options': [[v, v] for v in options.get('cities', [])]},
                    {'key': 'fixture_venue', 'label': 'Venue', 'options': [[v, v] for v in options.get('venues', [])]},
                    {'key': 'fixture_quantity', 'label': 'Quantity', 'options': [[str(v), str(v)] for v in (1, 2, 3, 4, 5, 6, 8, 10)]},
                    {'key': 'fixture_budget', 'label': 'Budget', 'options': [[str(v), str(v)] for v in (100, 200, 300, 500, 1000)]},
                ]})
            section['extra'] = extra
        sections.append(section)
    result.setdefault('extra', {}).setdefault('performer_trust', [
        {'title': '150%', 'body': 'Money-back guarantee'},
        {'title': 'Verified marketplace', 'body': 'Every order checked'},
        {'title': 'Trusted by Football Fans Since 2006', 'body': '20 years serving fans'},
        {'title': 'Secure checkout', 'body': 'Encrypted payments'},
    ])
    result['sections'] = sections
    return result


def related_performer_items(page):
    """Use published source-backed performer pages; never the football catalog."""
    pages = SitePage.objects.filter(is_published=True, extra__performer_source_slug__isnull=False).exclude(pk=page.pk).prefetch_related('sections').order_by('title')[:12]
    result = []
    for related in pages:
        hero = next((s for s in related.sections.all() if s.key == 'hero' and s.is_visible), None)
        result.append({'id': related.pk, 'title': related.title, 'href': '/' + related.slug,
                       'image_url': hero.background_image_url if hero else '', 'body': '', 'subtitle': '',
                       'is_visible': True, 'sort_order': len(result) * 10, 'extra': {'entity_type': 'performer'}})
    return result


def _dedupe_breadcrumbs(rows):
    """Drop empty labels, catalog-hash labels, and consecutive duplicates."""
    import re
    hex_label = re.compile(r'^[0-9a-f]{16,}(?:-tickets)?$', re.I)
    out = []
    for row in rows or []:
        label = str((row or {}).get('label') or '').strip()
        href = str((row or {}).get('href') or '').strip()
        if not label or hex_label.match(label.replace(' ', '')):
            continue
        if out and out[-1].get('label') == label and (not href or out[-1].get('href') == href):
            continue
        out.append({'label': label, **({'href': href} if href else {})})
    return out


def artist_breadcrumbs(page, breadcrumbs, locale='en'):
    """Use source category parents only when their local destination is published."""
    import json
    import re
    from pathlib import Path
    from urllib.parse import urlsplit
    from cms.seo_routes import normalize_path
    existing = [row for row in breadcrumbs if normalize_path(row.get('href') or '/') != '/artists']
    if locale != 'en':
        return _dedupe_breadcrumbs(existing)
    source_file = Path(__file__).resolve().parents[1] / 'seed_data' / 'performer_breadcrumbs.json'
    sources = json.loads(source_file.read_text())
    extra = page.extra or {}
    source = sources.get(extra.get('storefront_slug') or page.slug)
    if not source:
        return _dedupe_breadcrumbs(existing)
    result = []
    for row in source[:-1]:
        url = urlsplit(row.get('href') or '')
        if url.netloc not in ('', 'www.1boxoffice.com', '1boxoffice.com'):
            continue
        path = normalize_path(url.path)
        if path == '/artists':
            continue
        # Concert artists must not inherit a Sports / Artists directory crumb.
        label = str(row.get('label') or '').strip()
        if re.match(r'^sports?$', label, re.I):
            continue
        if SitePage.objects.filter(slug=path.strip('/'), is_published=True).exists():
            result.append({'label': label or row['label'], 'href': path})
    last = source[-1]
    result.append({
        'label': str(last.get('label') or page.title or '').strip() or page.title,
        'href': '/' + (extra.get('storefront_slug') or page.slug),
    })
    return _dedupe_breadcrumbs(result)


@lru_cache(maxsize=1)
def _reviewed_types():
    from cms.content.performer_source_packs import reviewed_performer_types
    return reviewed_performer_types()


def artist_schema_type(page):
    """Use reviewed identities, never infer a band from a music category."""
    from api.models import Performer
    extra = page.extra or {}
    # Exact reviewed source identity also corrects older imports that labelled
    # every concert performer as a MusicGroup. No name matching or DB writes.
    source = extra.get('source_url') or 'https://www.1boxoffice.com/en/' + str(extra.get('storefront_slug') or page.slug)
    reviewed = _reviewed_types().get(source)
    if reviewed:
        return {'person': 'Person', 'music_group': 'MusicGroup', 'sports_team': 'SportsTeam'}.get(reviewed, 'PerformingGroup')
    catalog_id = extra.get('catalog_id') or extra.get('entity_id')
    if catalog_id:
        schema_type = Performer.objects.filter(pk=str(catalog_id)).values_list('schema_type', flat=True).first()
        if schema_type:
            return {'person': 'Person', 'music_group': 'MusicGroup',
                    'sports_team': 'SportsTeam', 'other': 'PerformingGroup'}.get(schema_type, 'PerformingGroup')
    kind = (page.extra or {}).get('artist_type')
    if kind in ('person', 'group'):
        return {'person': 'Person', 'group': 'MusicGroup'}[kind]
    # Schema spec: never "Thing". A performer we cannot classify is a performing group.
    return 'PerformingGroup'
