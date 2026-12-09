"""Arabic editing on every admin edit screen.

``panel_for_request`` is called from ``dashboard.views._base_context``, so the
panel appears on a screen without changing that screen's own view or form.
It only reads. A failure here must never break the screen it is added to.
"""
import logging
from urllib.parse import urlencode

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from cms.arabic_inline import (ArabicEditError, catalog_panel, cms_panel, save_catalog, save_cms)
from cms.editorial import EditorialError
from dashboard.auth import admin_required

logger = logging.getLogger(__name__)

# url name -> kind of CMS row the screen edits. The row id is the ``pk`` in the URL.
ROW_SCREENS = {
    'cms-section-edit': 'section',
    'cms-footer-section-edit': 'section',
    'cms-auth-section-edit': 'section',
    'cms-section-item-edit': 'item',
    'cms-footer-section-item-edit': 'item',
    'cms-menu-edit': 'menu',
    'cms-footer-menu-edit': 'menu',
    'cms-nav-item-edit': 'nav_item',
    'cms-footer-nav-item-edit': 'nav_item',
    'page-seo-settings': 'page',
}
# Page settings screens: the page comes from the screen's own context.
NOT_PAGE_SETTINGS = {'translation-settings'}

# url name -> [(model attribute, label)] for catalogue names.
CATALOG_SCREENS = {
    'category-edit': (('name', 'Category name'),),
    'venue-edit': (('name', 'Venue name'),),
    'city-edit': (('name', 'City name'),),
    'country-edit': (('name', 'Country name'),),
    'performer-edit': (('name', 'Name'),),
    'tournament-edit': (('tournament_name', 'Tournament name'),),
    'event-edit': (
        ('match_name', 'Event name'), ('team_name_a', 'Home team'), ('team_name_b', 'Away team'),
        ('tournament_name', 'Tournament name'), ('stadium_name', 'Venue name'),
    ),
}

KIND_TITLES = {'page': 'page', 'section': 'section', 'item': 'item', 'menu': 'menu', 'nav_item': 'menu link'}


def _page_target(url_name, context):
    from cms.models import SitePage
    if not url_name or not url_name.endswith('-settings') or url_name in NOT_PAGE_SETTINGS \
            or url_name.startswith('settings-'):
        return None
    page = context.get('cms_page') or context.get('page')
    return ('page', page.pk) if isinstance(page, SitePage) and page.pk else None


def _cms_panel(request, context, url_name):
    kind = ROW_SCREENS.get(url_name)
    pk = request.resolver_match.kwargs.get('pk')
    if kind is None:
        target = _page_target(url_name, context)
        if target is None:
            return None
        kind, pk = target
    if pk is None:
        return None
    panel = cms_panel(kind, pk)
    if panel is None:
        return None
    panel['intro'] = ('Arabic saves on its own. English is saved with the form above. '
                      'If this page has a published Arabic release, publish it again to show changes.')
    panel['title'] = f'Arabic for this {KIND_TITLES[kind]}'
    panel['release_url'] = reverse('dashboard:release-readiness')
    panel['workspace_url'] = (f"{reverse('dashboard:cms-bilingual')}?"
                              f"{urlencode({'page_id': panel['page'].pk, 'object': f'{kind}:{pk}'})}")
    return panel


def _catalog_panel(context, url_name):
    instance = getattr(context.get('form'), 'instance', None)
    if instance is None or not getattr(instance, 'pk', None):
        return None
    panel = catalog_panel([(label, getattr(instance, attr, '')) for attr, label in CATALOG_SCREENS[url_name]])
    if panel is None:
        return None
    panel['intro'] = 'These names are shared. The Arabic name shows everywhere this name appears on the site.'
    panel['title'] = 'Arabic names'
    return panel


def panel_for_request(request, context):
    """Panel data for the current screen, or ``None`` when it has no editable Arabic."""
    match = getattr(request, 'resolver_match', None)
    url_name = getattr(match, 'url_name', None)
    if not url_name:
        return None
    try:
        panel = _catalog_panel(context, url_name) if url_name in CATALOG_SCREENS else _cms_panel(request, context, url_name)
    except Exception:  # never take the edit screen down because of the extra panel
        logger.exception('Arabic panel failed for %s', url_name)
        return None
    if panel is not None:
        panel['next'] = request.get_full_path()
    return panel


def _safe_next(request):
    target = request.POST.get('next', '')
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        return target
    return reverse('dashboard:home')


@admin_required
@require_POST
def arabic_save(request):
    """Save the Arabic fields of one screen. JSON for the page script, redirect without it."""
    post = request.POST
    wants_json = request.headers.get('x-requested-with') == 'XMLHttpRequest'
    status, errors, revision, changed = 200, {}, post.get('revision', ''), False
    try:
        if post.get('scope') == 'cms':
            changed = save_cms(request.dashboard_user, post.get('kind', ''), post.get('pk', ''), revision,
                               post, post.get('reason', ''))
            panel = cms_panel(post.get('kind', ''), post.get('pk', ''))
            revision = panel['revision'] if panel else ''
        elif post.get('scope') == 'catalog':
            changed = save_catalog(request.dashboard_user, post)
        else:
            raise ArabicEditError('Unknown Arabic edit request.')
        if not changed:
            message = 'No changes to save.'
        elif post.get('scope') == 'catalog':
            message = 'Arabic names saved.'
        else:
            message = 'Arabic saved. If this page has a published Arabic release, publish it again to show the change.'
        ok = True
    except ArabicEditError as exc:
        ok, message, errors, status = False, str(exc), exc.fields, 400
    except EditorialError as exc:
        ok, message, status = False, str(exc), 403
    if wants_json:
        return JsonResponse({'ok': ok, 'message': message, 'revision': revision, 'changed': changed,
                             'errors': {str(i): msgs for i, msgs in errors.items()}}, status=status)
    (messages.success if ok else messages.error)(request, message)
    return redirect(_safe_next(request))
