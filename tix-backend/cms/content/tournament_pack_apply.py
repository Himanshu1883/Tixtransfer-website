"""Apply a tournament copy pack to a SitePage (shared Premier League + JSON packs)."""

from __future__ import annotations

from typing import Any

from cms.models import PageSection, SectionItem, SitePage
from cms.pages.catalogs.tournament_entity import (
    TOURNAMENT_CATALOG_SECTION_KEYS,
    TOURNAMENT_ENTITY_SECTION_KEYS,
)
from cms.content.core import TRUSTPILOT_REVIEW_URL, _card, _section
from cms.content.football_browse_copy import (
    LIVE_WHY_US_CARDS,
    LIVE_WHY_US_CTA,
    LIVE_WHY_US_HEADING,
    LIVE_WHY_US_INTRO,
    LIVE_WHY_US_SUBHEADING,
)
from cms.content.tournament_pack_registry import BREADCRUMB_LABELS, get_tournament_copy_pack
from cms.content.tournament_shared_copy import enrich_tournament_pack
from cms.content.tournament_page_copy import generic_tournament_section_defaults


def _replace_section_cards(section: PageSection, rows: list[tuple[str, str]]) -> None:
    SectionItem.objects.filter(section=section).delete()
    for index, (title, body) in enumerate(rows, start=1):
        _card(section, title, index * 10, body=body)


def apply_tournament_copy_pack(page: SitePage, pack: dict[str, Any]) -> None:
    if pack.get('format') == 'storefront_sections_v1':
        apply_storefront_sections(page, pack)
        return
    short = BREADCRUMB_LABELS.get(pack.get('slug') or page.slug, page.title)
    pack = enrich_tournament_pack(pack, short_label=short)
    page.seo_title = pack.get('seo_title') or page.seo_title
    page.seo_description = pack.get('seo_description') or page.seo_description
    extra = dict(page.extra or {})
    breadcrumbs = pack.get('breadcrumbs')
    if not isinstance(breadcrumbs, list):
        slug = pack.get('slug') or page.slug
        breadcrumbs = [
            {'label': 'Football', 'href': '/football-tickets'},
            {'label': 'Football Leagues', 'href': '/football-tournaments'},
            {'label': short, 'href': f'/{slug}'},
        ]
    extra['breadcrumbs'] = breadcrumbs
    page.extra = extra
    page.save(update_fields=['seo_title', 'seo_description', 'extra', 'updated_at'])

    section_specs: dict[str, dict] = dict(pack.get('sections') or {})
    faqs = pack.get('faqs') or []
    steps = pack.get('how_to_buy_steps') or []
    bullets = pack.get('value_bullets') or []
    related_links = pack.get('related_links') or []
    pricing_table = pack.get('pricing_table')
    data_source = (pack.get('data_source') or '').strip()
    featured_sub = pack.get('featured_subheading') or "Don't Miss These"
    upcoming_suffix = pack.get('upcoming_heading_suffix') or short
    browse_body = pack.get('browse_teams_body') or f'Browse tickets by your favourite {short} team below.'

    for index, key in enumerate(TOURNAMENT_ENTITY_SECTION_KEYS, start=1):
        spec = section_specs.get(key, {})
        section_extra: dict = {'template_key': key, 'content_source': 'cms'}
        if key in TOURNAMENT_CATALOG_SECTION_KEYS:
            section_extra['source'] = 'catalog'
            if key == 'upcoming-events':
                section_extra['layout'] = 'fixtures_with_filters'
            if key == 'browse-teams':
                section_extra['limit'] = 32
        else:
            section_extra['source'] = 'cms'
            section_extra.setdefault('layout', 'rich_text')

        heading = spec.get('heading', '')
        body = spec.get('body', '')
        subheading = spec.get('subheading', '')

        if key == 'hero':
            heading = pack.get('hero_heading') or f'{short} Tickets'
            body = pack.get('hero_body') or body
            section_extra['heading_tag'] = 'h1'
        elif key == 'featured-fixtures':
            heading = heading or 'Featured Football Fixtures'
            section_extra['subheading'] = featured_sub
            section_extra['limit'] = 7
        elif key == 'upcoming-events':
            heading = heading or f'Upcoming {upcoming_suffix} Matches'
            section_extra['layout'] = 'fixtures_with_filters'
        elif key == 'browse-teams':
            heading = heading or f'{short} Teams'
            body = browse_body
        elif key == 'ticket-prices-by-club' and pricing_table:
            section_extra['pricing_table'] = pricing_table
        elif key == 'value-tips' and bullets:
            section_extra['bullets'] = bullets
        elif key == 'how-to-buy':
            section_extra['layout'] = 'steps'
        elif key == 'data-source' and data_source:
            body = data_source
        elif key == 'related-competitions' and related_links:
            section_extra['links'] = related_links
        elif key == 'stats':
            section_extra['layout'] = 'stat_row'
        elif key == 'reviews':
            heading = heading or 'We\'re rated as "Great" by our customers!'
            section_extra.update(
                {
                    'rating': '4.0',
                    'review_count': 330,
                    'source': 'Trustpilot',
                    'cta_href': TRUSTPILOT_REVIEW_URL,
                }
            )
        elif key == 'why-us':
            heading = LIVE_WHY_US_HEADING
            body = LIVE_WHY_US_INTRO
            section_extra['layout'] = 'benefits_grid'
            section_extra['subheading'] = LIVE_WHY_US_SUBHEADING
            subheading = LIVE_WHY_US_SUBHEADING
        elif key == 'faqs' and not heading:
            heading = f'Frequently Asked Questions About {short} Tickets'

        section = _section(
            page,
            key,
            index * 10,
            heading=heading,
            subheading=subheading or ('Our benefits' if key == 'why-us' else ''),
            body=body,
            cta_label=LIVE_WHY_US_CTA if key == 'why-us' else '',
            cta_href='/register' if key == 'why-us' else '',
            extra=section_extra,
        )

        if key == 'how-to-buy' and steps:
            _replace_section_cards(section, [(row[0], row[1]) for row in steps if len(row) >= 2])
        elif key == 'faqs' and faqs:
            _replace_section_cards(section, [(row[0], row[1]) for row in faqs if len(row) >= 2])
        elif key == 'why-us':
            _replace_section_cards(section, LIVE_WHY_US_CARDS)
        elif key == 'stats':
            _replace_section_cards(
                section,
                [
                    ('150%', 'Money-back guarantee'),
                    ('Verified marketplace', 'Every order checked'),
                    ('Trusted by Football Fans Since 2006', '20 years serving fans'),
                    ('Secure checkout', 'Encrypted payments'),
                ],
            )

    # Older HTML imports created a variable number of ``source-*`` rows.
    # Keep their data for recovery, but remove them from the public shape.
    from cms.preserve import is_cms_preserved
    for section in page.sections.exclude(key__in=TOURNAMENT_ENTITY_SECTION_KEYS):
        if is_cms_preserved(section.extra):
            continue
        if (section.extra or {}).get('content_source') == 'storefront':
            section.is_visible = False
            section.save(update_fields=['is_visible', 'updated_at'])


def apply_pack_for_page(page: SitePage) -> bool:
    pack = get_tournament_copy_pack(page.slug, str((page.extra or {}).get('title') or page.title))
    if pack is None:
        return False
    apply_tournament_copy_pack(page, pack)
    return True


def apply_storefront_sections(page: SitePage, pack: dict[str, Any]) -> None:
    """Import source copy into the shared tournament schema without changing live catalog data."""
    from django.db import transaction
    from django.utils.text import slugify
    from cms.preserve import is_cms_preserved

    def canonical_key(spec: dict[str, Any]) -> str:
        key = str(spec.get('key') or '').strip()
        heading = str(spec.get('heading') or '').strip().lower()
        if key in TOURNAMENT_ENTITY_SECTION_KEYS:
            return key
        if key.startswith('standout-matches-'):
            return 'standout-matches'
        if key.startswith('season-overview-'):
            return 'season-overview'
        if key.startswith('previous-season-'):
            return 'previous-season'
        if key.startswith('winners-table-'):
            return 'winners-table'
        if key.startswith('related-competitions-') or key == 'source-related-pages':
            return 'related-competitions'
        if any(term in heading for term in ('why book', 'why fans choose')):
            return 'why-us'
        if any(term in heading for term in ('frequently asked', 'faqs')):
            return 'faqs'
        if 'hospitality' in heading or 'vip ' in heading:
            return 'hospitality'
        if any(term in heading for term in ('seat', 'stand', 'circuit', 'venue', 'stadium', 'host cit', 'ground', 'at the grounds')):
            return 'seat-guide'
        if any(term in heading for term in ('delivery', 'entry', 'getting to', 'travel')):
            return 'delivery-entry'
        if 'how to buy' in heading:
            return 'how-to-buy'
        if any(term in heading for term in ('international fan', 'international buyer')):
            return 'international-buyers'
        if any(term in heading for term in ('without a', 'membership', 'ballot', 'allocation')):
            return 'no-membership'
        if 'on sale' in heading or 'go on sale' in heading:
            return 'when-on-sale'
        if 'sold out' in heading:
            return 'sold-out-guide'
        if any(term in heading for term in ('ticket and pass', 'ticket option', 'ticket categor', 'price', 'cost')):
            return 'average-prices' if 'average' in heading or 'how much' in heading else 'ticket-prices-by-club'
        if any(term in heading for term in ('tip', 'value')):
            return 'value-tips'
        if any(term in heading for term in ('away', 'allocation')):
            return 'away-tickets'
        if any(term in heading for term in ('super bowl', 'playoffs', 'final', 'derby', 'rivalry', 'match', 'round')):
            return 'standout-matches'
        if any(term in heading for term in ('winner', 'roll of honour', 'all-time')):
            return 'winners-table'
        if any(term in heading for term in ('previous season', 'last season', 'history', 'results')):
            return 'previous-season'
        if any(term in heading for term in ('related', 'competitions', 'more live sport')):
            return 'related-competitions'
        if any(term in heading for term in ('season', 'calendar', 'schedule', 'format', 'qualifying', 'group', 'race weekend', 'tournament works')):
            return 'season-overview'
        # Keep otherwise-unclassified source copy in the shared overview role,
        # with its original heading retained as a heading block.
        return 'season-overview'

    def canonical_specs() -> dict[str, dict[str, Any]]:
        merged: dict[str, dict[str, Any]] = {}
        for spec in pack.get('source_sections') or []:
            key = canonical_key(spec)
            incoming = dict(spec)
            incoming['key'] = key
            current = merged.get(key)
            if current is None:
                merged[key] = incoming
                continue
            heading = str(incoming.get('heading') or '').strip()
            blocks = list(current.get('blocks') or [])
            if heading and heading != current.get('heading'):
                blocks.append({'type': 'heading', 'text': heading, 'level': 2})
            blocks.extend(incoming.get('blocks') or [])
            current['blocks'] = blocks
            body_parts = [part for part in (current.get('body', ''), heading, incoming.get('body', '')) if part]
            current['body'] = '\n\n'.join(body_parts)
        return merged

    from cms.pages.catalogs.tournament_entity import TOURNAMENT_ENTITY_SECTION_KEYS

    tournament_name = str((page.extra or {}).get('title') or page.title or 'Tournament').strip()
    fallback = generic_tournament_section_defaults(tournament_name)
    specs = canonical_specs()
    fallback_headings = {
        'hero': f'{tournament_name} Tickets',
        'featured-fixtures': 'Featured events',
        'upcoming-events': f'Upcoming {tournament_name} Events',
        'browse-teams': f'{tournament_name} Teams',
        'popular-competitions': 'Popular Competitions',
        'intro-marketplace': f'{tournament_name} tickets on 1BoxOffice',
        'ticket-prices-by-club': f'{tournament_name} Ticket Prices',
        'average-prices': f'How Much Are {tournament_name} Tickets?',
        'no-membership': f'Buying {tournament_name} Tickets',
        'when-on-sale': f'When Do {tournament_name} Tickets Go on Sale?',
        'sold-out-guide': f'Finding {tournament_name} Tickets',
        'standout-matches': f'Key {tournament_name} Events',
        'hospitality': f'{tournament_name} Hospitality',
        'seat-guide': 'Choosing Your Seats',
        'away-tickets': f'{tournament_name} Away Tickets',
        'delivery-entry': 'Ticket Delivery and Entry',
        'how-to-buy': f'How to Buy {tournament_name} Tickets',
        'value-tips': 'Tips for Finding Better Value',
        'international-buyers': f'{tournament_name} Tickets for International Fans',
        'season-overview': f'The {tournament_name} Season and Format',
        'previous-season': f'{tournament_name} History and Results',
        'winners-table': f'{tournament_name} Winners',
        'history': '',
        'format': '',
        'records': '',
        'faqs': f'Frequently Asked Questions About {tournament_name} Tickets',
        'data-source': 'About these listings',
        'related-competitions': 'Related Events',
        'stats': f'{tournament_name} at a Glance',
        'reviews': 'Customer Reviews',
        'why-us': LIVE_WHY_US_HEADING,
    }

    with transaction.atomic():
        if not is_cms_preserved(page.extra):
            page.seo_title = pack.get('seo_title') or page.seo_title
            page.seo_description = pack.get('seo_description') or page.seo_description
        page.extra = {**(page.extra or {}), 'storefront_content_source': pack['source']}
        page.save(update_fields=['seo_title', 'seo_description', 'extra', 'updated_at'])
        imported = set()
        for index, key in enumerate(TOURNAMENT_ENTITY_SECTION_KEYS, start=1):
            spec = specs.get(key, {})
            from cms.pages.catalogs.tournament_entity import FIXED_TOURNAMENT_SECTION_KEYS
            strict = bool((page.extra or {}).get('strict_tournament_content'))
            if strict and key not in FIXED_TOURNAMENT_SECTION_KEYS and not spec and not (key == 'faqs' and pack.get('faqs')):
                continue
            imported.add(key)
            section = page.sections.filter(key=key).first()
            if section and is_cms_preserved(section.extra):
                continue
            if section and key in TOURNAMENT_CATALOG_SECTION_KEYS and (section.extra or {}).get('source') == 'catalog':
                # Preserve existing live fixture/team controls and copy while
                # keeping this canonical role in the shared API shape.
                if not section.heading:
                    section.heading = fallback_headings[key]
                    section.save(update_fields=['heading', 'updated_at'])
                extra = dict(section.extra or {})
                extra.setdefault('template_key', key)
                if extra != (section.extra or {}):
                    section.extra = extra
                    section.save(update_fields=['extra', 'updated_at'])
                continue
            generic = fallback.get(key, {}) if not strict or key in FIXED_TOURNAMENT_SECTION_KEYS else {}
            is_catalog = key in TOURNAMENT_CATALOG_SECTION_KEYS
            has_source_copy = key in specs
            heading = spec.get('heading', '') if has_source_copy else (generic.get('heading') or fallback_headings[key])
            body = (spec.get('body') or '') if has_source_copy else generic.get('body', '')
            if key in ('reviews', 'related-competitions'):
                heading = generic.get('heading') or heading
            section_extra = dict(generic.get('extra') or {})
            # Refreshing editorial copy must retain the separately imported photo attribution.
            if section and (section.extra or {}).get('image_import'):
                for image_key in ('image_import', 'image_credit', 'image_alt'):
                    if image_key in section.extra:
                        section_extra[image_key] = section.extra[image_key]
            section_extra.update({
                'source': 'catalog' if is_catalog else 'cms',
                'content_source': 'storefront' if has_source_copy else 'cms',
                'template_key': key,
                'layout': 'fixtures_with_filters' if key == 'upcoming-events' else section_extra.get('layout', 'rich_text'),
                'source_url': pack['source']['url'],
            })
            if key == 'featured-fixtures':
                section_extra['limit'] = section_extra.get('limit') or 7
            if key == 'browse-teams':
                section_extra['limit'] = section_extra.get('limit') or 32
            if key == 'why-us':
                section_extra['layout'] = 'benefits_grid'
                section_extra['subheading'] = spec.get('subheading') or LIVE_WHY_US_SUBHEADING
            if key == 'reviews' and not strict:
                section_extra.setdefault('rating', '4.0')
                section_extra.setdefault('review_count', 330)
                section_extra.setdefault('review_source', 'Trustpilot')
            if key == 'stats':
                section_extra['layout'] = 'stat_row'
            blocks = list(spec.get('blocks') or []) if has_source_copy else []
            defaults = {
                'heading': heading,
                'subheading': spec.get('subheading') or generic.get('subheading') or '',
                'body': body,
                'sort_order': ((FIXED_TOURNAMENT_SECTION_KEYS.index(key) + 1) * 10 if key in FIXED_TOURNAMENT_SECTION_KEYS else (index + len(FIXED_TOURNAMENT_SECTION_KEYS)) * 10) if strict else index * 10,
                'is_visible': True,
                'cta_label': spec.get('cta_label') or generic.get('cta_label', ''),
                'cta_href': spec.get('cta_href') or generic.get('cta_href', ''),
                'extra': {**section_extra, 'blocks': blocks},
            }
            if spec.get('widget'):
                defaults['extra']['widget'] = spec['widget']
            if spec.get('image_url'):
                defaults['extra']['image_url'] = spec['image_url']
            section, _ = PageSection.objects.update_or_create(page=page, key=key, defaults=defaults)
            # Retain old generated items for recovery without exposing duplicate/obsolete copy.
            for item in section.items.all():
                if not is_cms_preserved(item.extra):
                    item.is_visible = False
                    item.save(update_fields=['is_visible', 'updated_at'])
            from cms.content.tournament_shared_copy import tournament_shared_items

            for row in ([] if strict else tournament_shared_items(key, defaults['extra'], page_slug=page.slug)):
                item = section.items.filter(slug=row['slug']).first()
                if item and is_cms_preserved(item.extra):
                    continue
                item_defaults = {field: value for field, value in row.items() if field not in ('id', 'slug')}
                item_defaults['extra'] = {**item_defaults.get('extra', {}), 'content_source': 'storefront'}
                SectionItem.objects.update_or_create(section=section, slug=row['slug'], defaults=item_defaults)
            if key == 'faqs' and pack.get('faqs'):
                for position, row in enumerate(pack['faqs'], 1):
                    if not isinstance(row, (list, tuple)) or len(row) < 2:
                        continue
                    question, answer = str(row[0]), str(row[1])
                    item_slug = slugify(question)[:65] + '-' + str(position)
                    item = section.items.filter(slug=item_slug).first()
                    if item and is_cms_preserved(item.extra):
                        continue
                    SectionItem.objects.update_or_create(section=section, slug=item_slug, defaults={
                        'title': question, 'body': answer, 'sort_order': position * 10,
                        'extra': {'source': 'cms', 'content_source': 'storefront'}, 'is_visible': True,
                    })

        # Hide old, variable-key imported sections so the public API exposes the
        # same template keys for every tournament. Retain admin additions.
        for section in page.sections.exclude(key__in=imported):
            if is_cms_preserved(section.extra) or any(is_cms_preserved(item.extra) for item in section.items.all()):
                continue
            if (section.extra or {}).get('content_source') == 'storefront' or section.key in TOURNAMENT_ENTITY_SECTION_KEYS:
                section.is_visible = False
                section.save(update_fields=['is_visible', 'updated_at'])
