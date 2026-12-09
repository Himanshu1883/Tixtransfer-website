"""Admin presentation and curation for the homepage's popular team cards."""
from collections import defaultdict

from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.text import slugify

from api.models import Event, Performer
from cms.catalog.curation import (
    _apply_cms_override_to_catalog_item, _section_item_to_payload,
    catalog_entity_key, catalog_hidden_keys, item_entity_ref,
)
from cms.catalog.popular_teams_api import build_popular_teams_payload
from cms.models import PageSection
from cms.pages.catalogs.homepage import FOOTBALL_CATEGORY_FILTER, build_teams_section_items


def team_cards(section):
    """Keep hidden cards editable without changing the public serialization rules."""
    items = list(section.items.all().order_by('sort_order', 'id'))
    overrides = {}
    for item in items:
        ref = item_entity_ref(_section_item_to_payload(item))
        if ref:
            overrides[ref] = item
    live = build_popular_teams_payload(include_hidden=True).get('items') or []
    candidates = [(item, True) for item in live]
    seen_refs = {item_entity_ref(item) for item in live}
    for item in build_teams_section_items(section.extra or {}):
        if item_entity_ref(item) not in seen_refs:
            candidates.append((item, False))
    seen_items = {str(item.get('id')) for item in live if not item_entity_ref(item)}
    represented = {overrides[ref].pk for ref in seen_refs if ref in overrides}
    for item in items:
        ref = item_entity_ref(_section_item_to_payload(item))
        if item.pk not in represented and str(item.pk) not in seen_items and not any(item_entity_ref(row) == ref for row, _ in candidates if ref):
            candidates.append((_section_item_to_payload(item), False))
    hidden = catalog_hidden_keys(section.extra)
    by_pk = {str(item.pk): item for item in items}
    cards = []
    for payload, on_api in candidates:
        ref = item_entity_ref(payload)
        item = overrides.get(ref) if ref else by_pk.get(str(payload.get('id')))
        if item:
            payload = _apply_cms_override_to_catalog_item(payload, _section_item_to_payload(item))
        extra = payload.get('extra') or {}
        visible = (item.is_visible if item else bool(payload.get('is_visible', True))) and (not ref or catalog_entity_key(*ref) not in hidden)
        title = payload.get('title') or 'Untitled team'
        status = 'hidden' if not visible else ('published' if on_api and section.is_visible and section.page.is_published else 'draft')
        from django.conf import settings
        from urllib.parse import urljoin
        href = payload.get('href') or ''
        preview_url = urljoin(str(getattr(settings, 'FRONTEND_URL', '')).rstrip('/') + '/', href.lstrip('/'))
        cards.append({
            'preview_url': preview_url,
            'key': f'item:{item.pk}' if item else f'catalog:{ref[0]}:{ref[1]}',
            'rank': len(cards) + 1, 'title': title, 'href': payload.get('href') or '',
            'image_url': payload.get('image_url') or extra.get('logo_url') or '',
            'bg_image': payload.get('bg_image') or extra.get('bg_image') or '',
            'initials': ''.join(word[0] for word in title.split()[:2]).upper(),
            'entity_type': ref[0] if ref else '', 'entity_id': ref[1] if ref else '',
            'edit_pk': item.pk if item else None, 'is_visible': visible,
            'source': 'cms_override' if item and ref else ('cms' if item else 'catalog'),
            'source_label': 'CMS override' if item and ref else ('Custom card' if item else 'Catalog'),
            'status': status, 'status_label': status.title(),
            'event_count': 0, 'country': '', 'tournament': '', 'tournament_image': '', 'next_event': None,
        })
    _attach_fixture_details(cards)
    return cards


def _attach_fixture_details(cards):
    ids = {card['entity_id'] for card in cards if card['entity_type'] == 'team'}
    if not ids:
        return
    events = Event.objects.filter(FOOTBALL_CATEGORY_FILTER, match_date__gte=timezone.now()).filter(
        Q(team_id_a__in=ids) | Q(team_id_b__in=ids) | Q(performer_a_id__in=ids) | Q(performer_b_id__in=ids)
    ).select_related('tournament').order_by('match_date', 'event_id')
    fixtures = defaultdict(list)
    for event in events:
        for identity in {event.performer_a_id or event.team_id_a, event.performer_b_id or event.team_id_b} & ids:
            fixtures[identity].append(event)
    performers = {row.pk: row for row in Performer.objects.filter(pk__in=ids).only('performer_id', 'image')}
    # Name-only catalog teams use a slug as their identity.
    missing = ids - fixtures.keys()
    name_cards = {slugify(card['title']): card['entity_id'] for card in cards if card['entity_id'] in missing and slugify(card['title']) == card['entity_id']}
    if name_cards:
        for event in Event.objects.filter(FOOTBALL_CATEGORY_FILTER, match_date__gte=timezone.now()).select_related('tournament').order_by('match_date', 'event_id'):
            identities = {name_cards.get(slugify(event.team_name_a)), name_cards.get(slugify(event.team_name_b))} - {None}
            for identity in identities:
                fixtures[identity].append(event)
    for card in cards:
        if card['entity_type'] != 'team':
            continue
        rows = fixtures[card['entity_id']]
        card['event_count'] = len(rows)
        performer = performers.get(card['entity_id'])
        if not card['image_url'] and performer:
            card['image_url'] = performer.image
        if rows:
            event = rows[0]
            card.update(country=event.country_name, tournament=event.tournament_name or (event.tournament.tournament_name if event.tournament else ''),
                        tournament_image=event.tournament.tournament_image if event.tournament else '', next_event=event.match_date)


def update_team_cards(request, section, cards):
    """Set visibility explicitly so repeated requests cannot accidentally toggle it."""
    action = request.POST.get('action')
    selected = set(request.POST.getlist('keys'))
    available = {card['key']: card for card in cards}
    if action not in ('show', 'hide', 'edit') or not selected or selected - available.keys() or (action == 'edit' and len(selected) != 1):
        return HttpResponseBadRequest('Choose valid team cards and an action.')
    with transaction.atomic():
        section = PageSection.objects.select_for_update().select_related('page').get(pk=section.pk)
        if action == 'edit':
            card = available[next(iter(selected))]
            if card['edit_pk']:
                return redirect('dashboard:cms-section-item-edit', pk=card['edit_pk'])
            from cms.catalog.admin import upsert_catalog_override_section_item
            item, _ = upsert_catalog_override_section_item(section, section.page, card['entity_type'], card['entity_id'])
            if item is None:
                return HttpResponseBadRequest('This team is no longer available. Reload the page.')
            return redirect('dashboard:cms-section-item-edit', pk=item.pk)
        hidden = catalog_hidden_keys(section.extra)
        for key in selected:
            card = available[key]
            if card['entity_type'] and card['entity_id']:
                ref = catalog_entity_key(card['entity_type'], card['entity_id'])
                hidden.discard(ref) if action == 'show' else hidden.add(ref)
            if card['edit_pk']:
                item = section.items.select_for_update().get(pk=card['edit_pk'])
                item.is_visible = action == 'show'
                from dashboard.cms.preserve import preserve_section_item_extra
                preserve_section_item_extra(item)
                item.save(update_fields=['is_visible', 'extra', 'updated_at'])
        section.extra = {**(section.extra or {}), 'catalog_hidden': sorted(hidden)}
        from dashboard.cms.preserve import preserve_section_extra
        from cms.public_cache import bump_public_cache
        preserve_section_extra(section)
        section.save(update_fields=['extra', 'updated_at'])
        transaction.on_commit(bump_public_cache)
    if 'application/json' in request.headers.get('Accept', ''):
        return JsonResponse({'updated': len(selected)})
    messages.success(request, f'{len(selected)} team card(s) {"shown" if action == "show" else "hidden"}.')
    return redirect('dashboard:popular-teams')
