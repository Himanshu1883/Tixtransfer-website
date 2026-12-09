"""Small, read-only team context for the section authoring workspace."""
from django.conf import settings
from django.urls import reverse

from api.models import Performer
from cms.pages.catalogs.entity_detail import _team_events_qs
from cms.pages.entity_storefront_href import normalize_storefront_href
from cms.pages.teams_directory import team_storefront_slug


def team_editor_context(page, sections):
    extra = page.extra or {}
    identity = str(extra.get('catalog_id') or extra.get('entity_id') or '').strip()
    performer = Performer.objects.filter(pk=identity).first() if identity else None
    path = normalize_storefront_href(
        (performer.storefront_href if performer else '') or extra.get('storefront_href')
        or f'/teams/{team_storefront_slug(extra.get("title") or page.title)}'
    )
    preview = path if path.startswith(('http://', 'https://')) else str(
        getattr(settings, 'FRONTEND_URL', '')
    ).rstrip('/') + path
    return {
        'team_editor': True, 'team_performer': performer, 'preview_url': preview,
        'team_visible_sections': sum(section.is_visible for section in sections),
        'team_hidden_sections': sum(not section.is_visible for section in sections),
        'team_upcoming_events': _team_events_qs(page).count(),
        'entity_label': 'team', 'directory_label': 'Team pages',
        'directory_url': reverse('dashboard:team-pages'), 'entity_heading_icon': 'football',
        'catalog_edit_url': reverse('dashboard:performer-edit', args=[performer.pk]) if performer else '',
        'catalog_edit_label': 'Team logo & images',
    }


def event_editor_context(page, sections):
    from api.models import Event
    from cms.pages.event_slug import event_public_href

    extra = page.extra or {}
    identity = str(extra.get('catalog_id') or extra.get('event_id') or extra.get('entity_id') or '').strip()
    event = Event.objects.filter(pk=identity).first() if identity else None
    return {
        'team_editor': True, 'entity_event': event, 'is_event_editor': True,
        'preview_url': str(getattr(settings, 'FRONTEND_URL', '')).rstrip('/') + event_public_href(event) if event else '',
        'team_visible_sections': sum(section.is_visible for section in sections),
        'team_hidden_sections': sum(not section.is_visible for section in sections),
        'entity_label': 'event', 'directory_label': 'Event pages',
        'directory_url': reverse('dashboard:event-pages'), 'entity_heading_icon': 'calendar',
        'catalog_edit_url': reverse('dashboard:event-edit', args=[event.pk]) if event else '',
        'catalog_edit_label': 'Event catalog & images',
    }
