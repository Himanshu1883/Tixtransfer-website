"""Venue detail and seating pages built from the same editable CMS section models."""
from django.db import transaction
from django.utils.text import slugify
from cms.models import SitePage, PageSection
from cms.preserve import is_cms_preserved
from functools import lru_cache
import json
from pathlib import Path
from urllib.parse import urlsplit


def venue_slug(value):
    return value.removesuffix('-tickets').removesuffix('-seating-plan')


def venue_ticket_href(slug):
    slug = venue_slug(slug)
    source = venue_source_paths().get((slug, 'detail'))
    if source:
        return source
    if slug == 'anfield':
        slug = 'anfield-stadium'
    return '/' + slug + '-tickets'


@lru_cache(maxsize=1)
def venue_source_paths():
    """Verified production paths shared by canonical, alternates and venue tabs."""
    data = json.loads((Path(__file__).parent / 'content/venue_source_paths.json').read_text())
    return {(row['slug'], row['view']): row['path'] for row in data['paths']}



def venue_seating_href(slug):
    slug = venue_slug(slug)
    return venue_source_paths().get((slug, 'seating-plan'), f'/{slug}/seating-plan')


def ensure_venue_pages(row, pack=None):
    slug = row['slug']
    pack = pack or {}
    result = []
    for view in ('detail', 'seating-plan'):
        page_slug = slug + ('-tickets' if view == 'detail' else '-seating-plan')
        existing = SitePage.objects.filter(slug=page_slug).first()
        if existing and (existing.extra or {}).get('entity_kind') != 'venue':
            page_slug = 'venue-' + page_slug
            existing = SitePage.objects.filter(slug=page_slug).first()
            if existing and (existing.extra or {}).get('entity_kind') != 'venue':
                raise ValueError(f'{page_slug} belongs to another CMS page.')
        title = row['title'] + (' Tickets' if view == 'detail' else ' Seating Plan')
        href = venue_ticket_href(slug) if view == 'detail' else venue_seating_href(slug)
        source = pack.get(view) or {}
        # Live seating-plan URLs show the same guide as the ticket page. Two venues
        # (Velodrome, Stadio Friuli) have no seating pack of their own because the
        # live title is the commercial name, so the scrape was rejected. Use the
        # ticket guide. A seating pack that does have sections still wins.
        if view == 'seating-plan' and not source.get('source_sections'):
            borrowed = (pack.get('detail') or {}).get('source_sections') or []
            if borrowed:
                source = {**source, 'source_sections': borrowed}
        extra = {'entity_kind':'venue', 'venue_view':view, 'venue_slug':slug,
                 'catalog_id':str(row['id']), 'title':row['title'], 'subtitle':row.get('subtitle',''),
                 'fixtures_limit':250, 'public_href':href,
                 'tabs':[{'label':'Venue & tickets','href':venue_ticket_href(slug)},
                         {'label':'Seating plan','href':venue_seating_href(slug)}],
                 'breadcrumbs':[{'label':'Home','href':'/'},{'label':'Venues','href':'/venues'},{'label':row['title']}],
                 'ui':{'zoom_in':'Zoom in','zoom_out':'Zoom out','reset':'Reset view','open_map':'Open full seating plan'}}
        with transaction.atomic():
            page, created = SitePage.objects.get_or_create(slug=page_slug, defaults={
                'page_type':'entity_detail','title':title,'is_published':True,
                'seo_title':source.get('seo_title') or title, 'seo_description':source.get('seo_description',''), 'extra':extra})
            if not created:
                page.extra = {**extra, **(page.extra or {})}
                if not is_cms_preserved(page.extra):
                    page.seo_title=source.get('seo_title') or page.seo_title
                    page.seo_description=source.get('seo_description') or page.seo_description
                page.save(update_fields=['extra','seo_title','seo_description','updated_at'])
            from api.models import Event
            from cms.pages.catalogs.homepage import FOOTBALL_CATEGORY_FILTER
            category='Football stadium' if Event.objects.filter(stadium_name__iexact=row['title']).filter(FOOTBALL_CATEGORY_FILTER).exists() else 'Venue'
            specs=[{'key':'hero','heading':row['title'] if view == 'detail' else title,'subheading':category,'background_image_url':pack.get('hero_image',''), 'extra':{'source':'cms'}},
                   {'key':'upcoming-events','heading':f'Upcoming events at {row["title"]}', 'extra':{'source':'catalog'}}]
            if pack.get('map_image'):
                specs.insert(1,{'key':'seating-map','heading':f'{row["title"]} seating plan', 'background_image_url':pack['map_image'], 'cta_label':'Explore seating plan', 'cta_href':f'/venues/{slug}/seating-plan', 'extra':{'source':'cms','layout':'seating_map','image_alt':f'{row["title"]} seating map'}})
            for spec in source.get('source_sections',[]):
                if spec['key'] in ('hero','reviews','why-us') or not spec.get('blocks'): continue
                specs.append({'key':spec['key'], 'heading':spec.get('heading',''), 'body':spec.get('body',''),
                              'extra':{'source':'cms','layout':'rich_text','blocks':spec['blocks']}})
            borrowed_keys = []
            own_seating = bool((pack.get(view) or {}).get('source_sections'))
            for index,spec in enumerate(specs):
                key=spec.pop('key')
                if view == 'seating-plan' and not own_seating and key not in ('hero', 'upcoming-events', 'seating-map'):
                    borrowed_keys.append(key)
                section=page.sections.filter(key=key).first()
                if section and (is_cms_preserved(section.extra) or (section.extra or {}).get('complete_source_copy')):
                    # Creating the companion page must not reset verified editorial copy.
                    continue
                # Re-running seeds fills missing media without replacing an admin's image.
                if section and section.background_image_url: spec.pop('background_image_url',None)
                PageSection.objects.update_or_create(page=page,key=key,defaults={'sort_order':index*10,**spec})
            if borrowed_keys and result:
                _copy_section_arabic(result[0], page, borrowed_keys)
            result.append(page)
    return result


def _copy_section_arabic(source_page, target_page, keys):
    """Give a borrowed seating guide the Arabic already saved on the ticket page.

    Arabic is stored per section, so a new seating section would otherwise stay English.
    An Arabic value the seating section already has is left as it is."""
    from cms.models import LocaleString
    sources = {section.key: section for section in source_page.sections.filter(key__in=keys)}
    targets = {section.key: section for section in target_page.sections.filter(key__in=keys)}
    for key, source in sources.items():
        target = targets.get(key)
        if target is None:
            continue
        for row in LocaleString.objects.filter(object_type='cms.page_section', object_id=str(source.pk), locale='ar'):
            if not (row.value or '').strip():
                continue
            LocaleString.objects.get_or_create(
                object_type='cms.page_section', object_id=str(target.pk), field_name=row.field_name, locale='ar',
                defaults={'value': row.value})


def seating_slugs_missing_own_guide():
    """Venue slugs whose seating page has no guide of its own, while the ticket page does."""
    data = json.loads((Path(__file__).parent / 'content/venue_storefront_pages.json').read_text(encoding='utf-8'))
    return sorted(slug for slug, pack in data.items()
                  if (pack.get('detail') or {}).get('source_sections')
                  and not (pack.get('seating-plan') or {}).get('source_sections')
                  and (pack.get('row') or {}).get('slug'))


def fill_missing_seating_guides():
    """Add the ticket-page guide to seating pages that have none. Other venues are not rewritten."""
    data = json.loads((Path(__file__).parent / 'content/venue_storefront_pages.json').read_text(encoding='utf-8'))
    filled = []
    for slug in seating_slugs_missing_own_guide():
        pack = data[slug]
        ensure_venue_pages(pack['row'], pack)
        filled.append(slug)
    return filled


@lru_cache(maxsize=1)
def source_venue_aliases():
    """Exact verified source paths, not guessed stadium-name substitutions."""
    data = json.loads((Path(__file__).parent / 'content/venue_source_paths.json').read_text())
    return {(row['view'], row['slug']): row['catalog_slug'] for row in data['aliases']}



def resolve_venue_page(slug, view='detail'):
    pages = SitePage.objects.filter(page_type='entity_detail',is_published=True,
        extra__entity_kind='venue',extra__venue_view=view)
    normalized = venue_slug(slug)
    page = pages.filter(extra__venue_slug=normalized).first()
    if page is not None:
        return page
    if normalized.endswith('-stadium'):
        page = pages.filter(extra__venue_slug=normalized.removesuffix('-stadium')).first()
        if page is not None:
            return page
    from cms.pages.resolve import page_by_storefront_alias
    page = page_by_storefront_alias(pages, '/' + slug)
    if page is not None:
        return page
    catalog_slug = source_venue_aliases().get((view, normalized))
    return pages.filter(extra__venue_slug=catalog_slug).first() if catalog_slug else None


def create_catalog_venue_pages(sender, instance, created, raw=False, **kwargs):
    from api.services.catalog_reset import reset_import_active
    from api.services.catalog_import import catalog_import_active
    if reset_import_active() or catalog_import_active():
        return
    if not created or raw or not instance.name.strip():
        return
    row={'id':str(instance.pk),'slug':slugify(instance.name)[:120], 'title':instance.name,
         'subtitle':', '.join(filter(None,[instance.city_name,instance.country_name]))}
    def create():
        import logging
        try:
            ensure_venue_pages(row)
        except ValueError as exc:
            logging.getLogger(__name__).warning('Venue CMS page conflict: %s', exc)
    transaction.on_commit(create)


def venue_indexable(page):
    """SEO task 15: a venue page is indexable (and in the sitemap) only when it has written content
    or at least one upcoming event. Venues that no longer host events and have no copy (Highbury)
    become noindex and leave the sitemap. Other pages are not affected."""
    extra = page.extra or {}
    if extra.get('entity_kind') != 'venue':
        return True
    if extra.get('venue_view') == 'seating-plan':
        from api.models import Venue
        from cms.venue_seat_map import resolve_map
        venue = Venue.objects.filter(pk=str(extra.get('catalog_id') or '')).first()
        section = page.sections.filter(key='seating-map', is_visible=True).first()
        if resolve_map(venue, section)[0]:
            return True
        return any(seating_section(s) and bool(s.body or (s.extra or {}).get('blocks') or s.items.filter(is_visible=True).exists()) for s in page.sections.filter(is_visible=True))
    if page.pk and page.sections.filter(is_visible=True).exclude(body='').exists():
        return True
    venue_id = str(extra.get('catalog_id') or '')
    if not venue_id:
        return False
    from api.models import Event
    from cms.event_lifecycle import upcoming_events
    return upcoming_events(Event.objects.filter(venue_id=venue_id)).exists()


def seating_section(section):
    """Explicit seating guides only; copied venue history/ticket sales are excluded."""
    import re
    return bool(re.search(r'(seat|stand-guide|best-views|away-section|accessib)', section.key, re.I))
