from __future__ import annotations

from django.db import transaction
from cms.public_cache import batch_public_cache_invalidation
from cms.pages.entity_catalog import build_artists_index, build_teams_index, build_tournaments_index
from api.models import Event
from cms.pages.event_slug import event_page_slug, event_public_href, event_storefront_slug
from cms.pages.kinds import (
    DIRECTORY_ARTISTS,
    DIRECTORY_FOOTBALL_TEAMS,
    DIRECTORY_FOOTBALL_TOURNAMENTS,
    ENTITY_ARTIST,
    ENTITY_EVENT,
    ENTITY_TEAM,
    ENTITY_TOURNAMENT,
)
from cms.hub_slugs import safe_entity_page_slug
from cms.models import SitePage
from cms.content.core import TRUSTPILOT_REVIEW_URL, _card, _section


def entity_page_slug(name: str, catalog_id: str) -> str:
    from cms.slugs import replace_restricted_slug_terms, storefront_slugify

    base = replace_restricted_slug_terms(storefront_slugify(name)[:70] or storefront_slugify(catalog_id)[:70] or catalog_id)
    if not base.endswith('-tickets'):
        return f'{base}-tickets'
    return base


def _event_breadcrumbs(event: Event, page_slug: str) -> list[dict[str, str]]:
    name = event.match_name or event.event_id
    parent = (event.parent_category_name or '').strip().lower()
    if parent == 'football':
        hub = ('Football', '/football-tickets')
    elif parent in ('music', 'concert', 'concerts'):
        hub = ('Music & shows', '/music-tickets')
    elif parent == 'sports':
        hub = ('Sports', '/sports-tickets')
    else:
        hub = ('Events', '/events')
    return [
        {'label': 'Home', 'href': '/'},
        {'label': hub[0], 'href': hub[1]},
        {'label': name, 'href': event_public_href(event)},
    ]


def _breadcrumbs(kind: str, name: str, page_slug: str) -> list[dict[str, str]]:
    if kind == ENTITY_EVENT:
        return []
    if kind == ENTITY_ARTIST:
        return [
            {'label': 'Home', 'href': '/'},
            {'label': name, 'href': f'/{page_slug}'},
        ]
    if kind == ENTITY_TEAM:
        return [
            {'label': 'Home', 'href': '/'},
            {'label': 'Football', 'href': '/football-tickets'},
            {'label': name, 'href': f'/{page_slug}'},
        ]
    return [
        {'label': 'Home', 'href': '/'},
        {'label': 'Football Tournaments', 'href': f'/{DIRECTORY_FOOTBALL_TOURNAMENTS}'},
        {'label': name, 'href': f'/{page_slug}'},
    ]


def _entity_extra(
    kind: str,
    catalog_id: str,
    name: str,
    page_slug: str,
    *,
    image_url: str = '',
    subtitle: str = '',
) -> dict:
    return {
        'entity_kind': kind,
        'catalog_id': catalog_id,
        'title': name,
        'image_url': image_url,
        'subtitle': subtitle,
        'fixtures_limit': 24,
        'breadcrumbs': _breadcrumbs(kind, name, page_slug),
    }


def _seed_entity_detail_sections(
    page: SitePage,
    name: str,
    *,
    kind: str,
    fill_cards: bool,
) -> None:
    if kind == ENTITY_EVENT:
        return

    if kind == ENTITY_ARTIST:
        upcoming_heading = f'Upcoming {name} Events'
        about_heading = f'About {name} Live Shows'
        about_body = (
            f'Browse resale listings for {name} concerts and live dates. When shows are on sale, '
            'seat area and price are shown on each listing before you checkout.'
        )
        how_heading = f'How to Buy {name} Tickets on 1BoxOffice'
        faq_heading = f'Tips for Finding {name} Tickets'
    elif kind == ENTITY_TEAM:
        upcoming_heading = f'Upcoming {name} Fixtures'
        about_heading = f'About {name} Tickets'
        about_body = (
            f'Buy verified tickets for {name} home and away fixtures. Listings show seat area, '
            'delivery method and price before you checkout — every order includes the 150% guarantee.'
        )
        how_heading = f'How to Buy {name} Tickets on 1BoxOffice'
        faq_heading = f'{name} Ticket FAQs'
    else:
        upcoming_heading = f'Upcoming {name} Fixtures'
        about_heading = f'About {name}'
        about_body = (
            f'Browse verified resale tickets for {name}. Knockout rounds and marquee fixtures '
            'tend to sell fastest — compare listings by date and venue below.'
        )
        how_heading = f'How to Buy {name} Tickets on 1BoxOffice'
        faq_heading = f'{name} Ticket FAQs'

    _section(
        page,
        'hero',
        10,
        heading=f'{name} Tickets',
        body=(
            f'Find verified {name} tickets on 1BoxOffice. Listings update as new dates go on sale — '
            'every order is covered by our 150% money-back guarantee.'
        ),
        extra={'heading_tag': 'h1'},
    )
    _section(
        page,
        'upcoming-events',
        20,
        heading=upcoming_heading,
        extra={'source': 'catalog'},
    )
    _section(page, 'about', 30, heading=about_heading, body=about_body)
    _section(page, 'how-to-buy', 40, heading=how_heading, extra={'layout': 'steps'})
    reviews = _section(
        page,
        'reviews',
        50,
        heading='What Fans Say About Us',
        subheading='Verified Reviews',
        cta_label='Read on Trustpilot',
        cta_href=TRUSTPILOT_REVIEW_URL,
        extra={
            'rating': '4.0',
            'review_count': 330,
            'source': 'Trustpilot',
            'cta_href': TRUSTPILOT_REVIEW_URL,
        },
    )
    _section(page, 'faqs', 60, heading=faq_heading)

    if not fill_cards:
        return

    how = page.sections.filter(key='how-to-buy').first()
    if how and not how.items.exists():
        steps = [
            ('Find the match or show', f'Open a {name} date from the list above.'),
            ('Sign in or register', 'Create an account to complete checkout.'),
            ('Choose your seats', 'Compare areas and prices on the venue map.'),
            ('Complete payment', 'Your order is protected by the 150% guarantee.'),
        ]
        for index, (title, body) in enumerate(steps, start=1):
            _card(how, title, index * 10, body=body)

    if reviews and not reviews.items.exists():
        _card(
            reviews,
            'Smooth purchase',
            10,
            body='Tickets arrived on time and matched the listing.',
            extra={
                'author': 'Verified buyer',
                'country': 'UK',
                'date': '',
                'review_stars': '5',
            },
        )

    faqs = page.sections.filter(key='faqs').first()
    if faqs and not faqs.items.exists():
        faq_rows = [
            (
                'When do new dates appear?',
                f'As soon as {name} fixtures are listed by sellers, they appear in the events list above.',
            ),
            (
                'What if there are no events listed?',
                'Set a notification or check back — listings are added as they become available.',
            ),
        ]
        for index, (title, body) in enumerate(faq_rows, start=1):
            _card(faqs, title, index * 10, body=body)


def _ensure_entity_page(
    kind: str,
    catalog_id: str,
    name: str,
    *,
    slug: str | None = None,
    image_url: str = '',
    subtitle: str = '',
) -> SitePage:
    # Explicit admin renames must survive catalog requests and later syncs.
    from django.db.models import Q
    existing = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind=kind).filter(
        Q(extra__catalog_id=str(catalog_id)) | Q(extra__entity_id=str(catalog_id))).first()
    if existing and (existing.extra or {}).get('cms_preserved'):
        return existing
    page_slug = safe_entity_page_slug(name, catalog_id, preferred=slug)
    display_name = (name or page_slug).strip()
    page_extra = _entity_extra(
        kind,
        catalog_id,
        display_name,
        page_slug,
        image_url=image_url,
        subtitle=subtitle,
    )
    # update_or_create below replaces `extra`; an admin's manual breadcrumb trail must survive it.
    from cms.pages.manual_breadcrumbs import MANUAL_KEY
    kept_trail = ((SitePage.objects.filter(slug=page_slug).values_list('extra', flat=True).first()) or {}).get(MANUAL_KEY)
    if kept_trail:
        page_extra[MANUAL_KEY] = kept_trail
    page, created = SitePage.objects.update_or_create(
        slug=page_slug,
        defaults={
            'title': display_name,
            'page_type': SitePage.TYPE_ENTITY_DETAIL,
            'is_published': True,
            'seo_title': f'{display_name} Tickets | 1BoxOffice',
            'seo_description': (
                f'{display_name} tickets — verified resale listings with 150% money-back guarantee.'
            ),
            'extra': page_extra,
        },
    )
    if created and kind not in (ENTITY_TEAM, ENTITY_TOURNAMENT):
        _seed_entity_detail_sections(page, display_name, kind=kind, fill_cards=True)
    else:
        extra = dict(page.extra or {})
        extra.update(
            _entity_extra(
                kind,
                catalog_id,
                display_name,
                page_slug,
                image_url=image_url or extra.get('image_url') or '',
                subtitle=subtitle or extra.get('subtitle') or '',
            )
        )
        page.extra = extra
        page.title = display_name
        page.seo_title = f'{display_name} Tickets | 1BoxOffice'
        page.save(update_fields=['extra', 'title', 'seo_title', 'updated_at'])
    return page


# Batch outside atomic so committed section signals publish one revision.
@batch_public_cache_invalidation()
@transaction.atomic
def ensure_artist_entity_page(
    catalog_id: str,
    name: str,
    *,
    slug: str | None = None,
    image_url: str = '',
    subtitle: str = '',
) -> SitePage:
    return _ensure_entity_page(
        ENTITY_ARTIST,
        catalog_id,
        name,
        slug=slug,
        image_url=image_url,
        subtitle=subtitle,
    )


# Batch outside atomic so committed section signals publish one revision.
@batch_public_cache_invalidation()
@transaction.atomic
def ensure_team_entity_page(
    catalog_id: str,
    name: str,
    *,
    slug: str | None = None,
    image_url: str = '',
    subtitle: str = '',
) -> SitePage:
    from cms.content.team_entity_page import seed_team_entity_page_sections

    page = _ensure_entity_page(
        ENTITY_TEAM,
        catalog_id,
        name,
        slug=slug,
        image_url=image_url,
        subtitle=subtitle,
    )
    from cms.models import PageSection

    replace = not PageSection.objects.filter(page=page).exists()
    seed_team_entity_page_sections(page, replace=replace)
    return page


# Batch outside atomic so committed section signals publish one revision.
@batch_public_cache_invalidation()
@transaction.atomic
def ensure_tournament_entity_page(
    catalog_id: str,
    name: str,
    *,
    slug: str | None = None,
    image_url: str = '',
    subtitle: str = '',
) -> SitePage:
    from cms.models import PageSection
    from cms.content.tournament_entity_page import seed_tournament_entity_page_sections

    page = _ensure_entity_page(
        ENTITY_TOURNAMENT,
        catalog_id,
        name,
        slug=slug,
        image_url=image_url,
        subtitle=subtitle,
    )
    extra = dict(page.extra or {})
    extra['storefront_slug'] = page.slug
    extra.setdefault('storefront_template', 'tournament-v1')
    extra.setdefault('strict_tournament_content', True)
    page.extra = extra
    page.save(update_fields=['extra', 'updated_at'])
    replace = not PageSection.objects.filter(page=page).exists()
    seed_tournament_entity_page_sections(page, replace=replace)
    return page


# Batch outside atomic so committed section signals publish one revision.
@batch_public_cache_invalidation()
@transaction.atomic
def ensure_tournament_entity_page_for_model(tournament: Tournament, *, slug: str | None = None) -> SitePage:
    from cms.pages.tournament_slug import tournament_page_slug

    page_slug = slug or tournament_page_slug(tournament)
    return ensure_tournament_entity_page(
        tournament.tournament_id,
        tournament.tournament_name or tournament.tournament_id,
        slug=page_slug,
        image_url=tournament.tournament_image or '',
        subtitle=tournament.parent_category_name or tournament.category_name or '',
    )


def sync_all_artist_entity_pages(limit: int = 5000) -> int:
    rows = build_artists_index(limit=limit)
    for row in rows:
        ensure_artist_entity_page(
            row['id'],
            row['title'],
            slug=row['slug'],
            image_url=row.get('image_url') or '',
        )
    return len(rows)


def sync_all_team_entity_pages(limit: int = 5000) -> int:
    rows = build_teams_index(limit=limit)
    for row in rows:
        ensure_team_entity_page(
            row['id'],
            row['title'],
            slug=row['slug'],
            image_url=row.get('image_url') or '',
            subtitle=row.get('subtitle') or '',
        )
    return len(rows)


def sync_all_tournament_entity_pages(limit: int = 5000) -> int:
    from cms.content.tournament_catalog_sync import sync_tournament_catalog_fast

    return sync_tournament_catalog_fast(
        limit=limit,
        ensure_sections=True,
        apply_priority_packs=True,
    )


def _seed_event_detail_sections(page: SitePage, event: Event, *, fill_cards: bool) -> None:
    name = event.match_name or event.event_id
    venue_line = ', '.join(
        part for part in (event.stadium_name, event.city_name, event.country_name) if part
    )
    date_line = event.event_date_formatted or (str(event.match_date) if event.match_date else '')
    _section(
        page,
        'hero',
        10,
        heading=name,
        body=venue_line or event.tournament_name or '',
        extra={
            'heading_tag': 'h1',
            'match_date': date_line,
            'match_time': event.match_time or '',
            'price_from': event.price_with_symbol or '',
            'venue': event.stadium_name or '',
            'city': event.city_name or '',
            'country': event.country_name or '',
        },
    )
    _section(
        page,
        'event-facts',
        15,
        heading='Event details',
        extra={'source': 'catalog', 'layout': 'event_facts'},
    )
    _section(
        page,
        'related-events',
        20,
        heading='More events like this',
        extra={'source': 'catalog', 'limit': 12},
    )
    _section(
        page,
        'about',
        30,
        heading=f'About {name}',
        body=(
            f'Compare verified resale tickets for {name}. '
            f'{venue_line + ". " if venue_line else ""}'
            'Every order on 1BoxOffice includes the 150% money-back guarantee.'
        ),
    )
    _section(page, 'how-to-buy', 40, heading='How to buy tickets', extra={'layout': 'steps'})
    from cms.pages.catalogs.event_fixture import ensure_event_fixture_sections

    ensure_event_fixture_sections(page, event)
    reviews = _section(
        page,
        'reviews',
        50,
        heading='What fans say',
        subheading='Verified Reviews',
        cta_label='Read on Trustpilot',
        cta_href=TRUSTPILOT_REVIEW_URL,
        extra={
            'rating': '4.0',
            'review_count': 330,
            'source': 'Trustpilot',
            'cta_href': TRUSTPILOT_REVIEW_URL,
        },
    )
    _section(page, 'faqs', 60, heading=f'{name} ticket FAQs')

    if not fill_cards:
        return
    how = page.sections.filter(key='how-to-buy').first()
    if how and not how.items.exists():
        steps = [
            ('Choose your listing', 'Compare verified sellers by section, price and delivery method.'),
            ('Sign in or register', 'An account is required to checkout and receive tickets.'),
            ('Review delivery', 'Check mobile transfer, e-ticket or postal delivery before you pay.'),
            ('Complete secure payment', 'Your order is protected by the 150% guarantee.'),
        ]
        for index, (title, body) in enumerate(steps, start=1):
            _card(how, title, index * 10, body=body, extra={'step': index})
    if reviews and not reviews.items.exists():
        _card(
            reviews,
            'Great experience',
            10,
            body='Tickets arrived as described and entry was smooth.',
            extra={'author': 'Verified buyer', 'country': 'UK', 'date': '', 'review_stars': '5'},
        )
    faqs = page.sections.filter(key='faqs').first()
    if faqs and not faqs.items.exists():
        rows = [
            ('When will I receive my tickets?', 'Delivery timing is shown on each listing before checkout.'),
            ('Are these tickets guaranteed?', 'Yes — every order includes the 150% money-back guarantee.'),
        ]
        for index, (title, body) in enumerate(rows, start=1):
            _card(faqs, title, index * 10, body=body)


# Batch outside atomic so committed section signals publish one revision.
@batch_public_cache_invalidation()
@transaction.atomic
def ensure_event_entity_page(event: Event, *, slug: str | None = None) -> SitePage:
    page_slug = slug or event_page_slug(event)
    name = (event.match_name or event.event_id).strip()
    extra = {
        'entity_kind': ENTITY_EVENT,
        'catalog_id': event.event_id,
        'event_id': event.event_id,
        'title': name,
        'image_url': event.team_image_a or event.stadium_image or '',
        'subtitle': event.tournament_name or '',
        'fixtures_limit': 12,
        'breadcrumbs': _event_breadcrumbs(event, page_slug),
        # The public URL's slug (/<tournament>-<match>-tickets): resolve_event() finds the page
        # by it directly, and event_public_href() turns it into the ticket page link.
        'storefront_slug': event_storefront_slug(event),
        'tournament_id': event.tournament_id_external or '',
        'tournament_name': event.tournament_name or '',
    }
    seo_title = f'{name} Tickets | 1BoxOffice'
    seo_description = (
        f'Buy verified tickets for {name}. '
        f'{event.stadium_name + ", " if event.stadium_name else ""}'
        f'{event.city_name or ""} — 150% money-back guarantee.'
    ).strip()
    # get_or_create, not update_or_create: re-syncing must not replace `extra` (losing the admin's
    # cms_preserved flag and the import record), the SEO copy or an admin's unpublish.
    page, created = SitePage.objects.get_or_create(
        slug=page_slug,
        defaults={
            'title': name,
            'page_type': SitePage.TYPE_ENTITY_DETAIL,
            'is_published': True,
            'seo_title': seo_title,
            'seo_description': seo_description,
            'extra': extra,
        },
    )
    if created:
        _seed_event_detail_sections(page, event, fill_cards=True)
    else:
        from cms.preserve import is_cms_preserved

        merged = {**(page.extra or {}), **extra}
        page.extra = merged
        page.title = name
        # Generated SEO copy follows the catalog; an admin's or the live-site import's stays.
        if not is_cms_preserved(merged) and not merged.get('event_storefront_source'):
            page.seo_title = seo_title
            page.seo_description = seo_description
        page.save(update_fields=['extra', 'title', 'seo_title', 'seo_description', 'updated_at'])
        # Pages seeded before fixture pages existed get their match lists on the next sync.
        from cms.pages.catalogs.event_fixture import ensure_event_fixture_sections

        ensure_event_fixture_sections(page, event)
    return page


def reset_event_entity_page_sections(page: SitePage, event: Event) -> None:
    """Dashboard "Reset section structure": every section (imported or edited) goes, the default
    sections and match lists come back, and the generated SEO copy returns. The live-site copy is
    imported again by the next catalog sync."""
    with transaction.atomic():
        page.sections.all().delete()
        # Without the import record the next catalog sync imports the live-site copy again.
        dropped = ('event_storefront_source', 'event_storefront_checked_at', 'cms_preserved')
        extra = {key: value for key, value in (page.extra or {}).items() if key not in dropped}
        page.extra = extra
        page.save(update_fields=['extra', 'updated_at'])
        _seed_event_detail_sections(page, event, fill_cards=True)
    ensure_event_entity_page(event, slug=page.slug)


def sync_all_event_entity_pages(limit: int = 5000) -> int:
    from cms.pages.catalogs.homepage import _upcoming_events

    rows = list(_upcoming_events().order_by('match_date', 'match_name')[:limit])
    seen: set[str] = set()
    for event in rows:
        slug = event_page_slug(event, existing=seen)
        ensure_event_entity_page(event, slug=slug)
    return len(rows)


# Backwards-compatible alias
artist_page_slug = entity_page_slug
