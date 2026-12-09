"""Manage team storefront URLs without changing CMS page identifiers."""
import re
from django.core.exceptions import ValidationError
from django.db import transaction
from cms.models import SitePage
from cms.pages.entity_storefront_href import normalize_storefront_href, sync_storefront_href_to_catalog_row
from cms.pages.teams_directory import team_storefront_slug

@transaction.atomic
def update_team_url_suffix(pages, suffix='-tickets', action='add', *, skip_conflicts=False, skipped=None):
    suffix = suffix.strip()
    if not re.fullmatch(r'-[a-z0-9]+(?:-[a-z0-9]+)*', suffix) or action not in ('add','remove'):
        raise ValidationError('Use a suffix such as -tickets and choose add or remove.')
    pages = list(pages)
    from api.models import Performer
    changes = []
    targets = set()
    selected = {page.pk for page in pages}
    occupied = {}
    from cms.seo_routes import page_path
    for other in SitePage.objects.exclude(pk__in=selected):
        occupied.setdefault(page_path(other), []).append(other.slug)
    for page in pages:
        extra = page.extra or {}
        identity = str(extra.get('catalog_id') or extra.get('entity_id') or '')
        performer = Performer.objects.filter(pk=identity).first() if identity else None
        old = normalize_storefront_href((performer.storefront_href if performer else '') or extra.get('storefront_href') or '/' + team_storefront_slug(page.title))
        if not re.fullmatch(r'/[a-z0-9-]+', old):
            raise ValidationError(f'{page.title}: edit the custom URL manually before applying a suffix.')
        new = old if (action == 'add' and old.endswith(suffix)) else old + suffix if action == 'add' else old[:-len(suffix)] if old.endswith(suffix) else old
        if new == '/' or new in occupied or new in targets:
            message = f'{page.slug}: URL conflict or empty slug: {new}'
            if new in occupied:
                message += f' (existing CMS pages: {", ".join(occupied[new])})'
            if skip_conflicts:
                if skipped is not None:
                    skipped.append(message)
                continue
            raise ValidationError(message + '. No changes were saved.')
        targets.add(new)
        changes.append((page, identity, old, new))
    count = 0
    for page, identity, old, new in changes:
        if old == new:
            continue
        extra = dict(page.extra or {})
        extra['storefront_aliases'] = list(dict.fromkeys([*(extra.get('storefront_aliases') or []), old]))
        extra['storefront_href'] = new
        seo = dict(extra.get('seo') or {})
        if normalize_storefront_href(seo.get('public_path', '')) == old:
            seo['public_path'] = new
            extra['seo'] = seo
        extra['cms_preserved'] = True
        page.extra = extra
        page.save(update_fields=['extra','updated_at'])
        if identity:
            sync_storefront_href_to_catalog_row(entity_kind='team', catalog_id=identity, storefront_href=new)
        count += 1
    from cms.pages.entity_storefront_href import clear_entity_page_href_index_cache
    from cms.public_cache import bump_public_cache
    clear_entity_page_href_index_cache()
    transaction.on_commit(bump_public_cache)
    return count
