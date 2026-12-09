"""Team / club card backgrounds for CMS storefront items."""

from __future__ import annotations

from typing import Any, Iterable

from django.utils.text import slugify

from api.models import Performer
from cms.catalog.curation import item_entity_ref
from cms.event_bg_scraper import _manifest_url_for_team
from cms.media_assets import asset_public_url, library_media_for_site_path

_LIBRARY_BG_EXTENSIONS = ('.jpg', '.webp', '.jpeg', '.png')


def _team_card_lookup_key(team_id: str, team_name: str = '') -> str:
    tid = (team_id or '').strip()
    if tid:
        return tid
    name = (team_name or '').strip()
    return slugify(name) or name


def _library_team_bg_url(team_id: str) -> str:
    safe = (team_id or '').strip()
    if not safe:
        return ''
    for ext in _LIBRARY_BG_EXTENSIONS:
        asset = library_media_for_site_path(f'teams/bg/{safe}{ext}')
        if asset:
            url = asset_public_url(asset, None)
            if url:
                return url
    return ''


def _batch_library_team_bg_urls(team_ids: list[str]) -> dict[str, str]:
    """One query for CMS library backgrounds under teams/bg/."""
    if not team_ids:
        return {}
    paths: list[str] = []
    path_owner: dict[str, str] = {}
    for tid in team_ids:
        for ext in _LIBRARY_BG_EXTENSIONS:
            path = f'teams/bg/{tid}{ext}'
            paths.append(path)
            path_owner[path] = tid
    from cms.models import CmsMediaAsset

    found: dict[str, str] = {}
    for asset in CmsMediaAsset.objects.filter(library_path__in=paths).only('library_path', 'file'):
        owner = path_owner.get(asset.library_path or '')
        if not owner or owner in found:
            continue
        url = asset_public_url(asset, None)
        if url:
            found[owner] = url
    return found


def batch_team_bg_images(refs: list[tuple[str, str]]) -> dict[str, str]:
    """Resolve team card backgrounds for many rows (homepage teams section)."""
    if not refs:
        return {}
    keys = [_team_card_lookup_key(tid, name) for tid, name in refs]
    performer_ids = list({(tid or '').strip() for tid, _ in refs if (tid or '').strip()})
    by_performer_id: dict[str, str] = {}
    if performer_ids:
        for row in Performer.objects.filter(performer_id__in=performer_ids).only('performer_id', 'bg_image'):
            bg = (row.bg_image or '').strip()
            if bg:
                by_performer_id[row.performer_id] = bg
        library = _batch_library_team_bg_urls(
            [pid for pid in performer_ids if pid not in by_performer_id],
        )
        by_performer_id.update(library)

    out: dict[str, str] = {}
    for (tid, name), key in zip(refs, keys, strict=True):
        pid = (tid or '').strip()
        bg = by_performer_id.get(pid, '') if pid else ''
        if not bg:
            manifest = _manifest_url_for_team((name or '').strip())
            if manifest:
                bg = manifest
        if bg:
            out[key] = bg
    return out


def team_bg_image(team_id: str, team_name: str = '') -> str:
    tid = (team_id or '').strip()
    if tid:
        from cms.pages.entity_storefront_href import navigation_performer
        performer = navigation_performer(tid)
        if performer and (performer.bg_image or '').strip():
            return performer.bg_image.strip()
        library = _library_team_bg_url(tid)
        if library:
            return library
    name = (team_name or '').strip()
    if name:
        manifest = _manifest_url_for_team(name)
        if manifest:
            return manifest
    return ''


def apply_team_card_catalog_fields(item: dict[str, Any], *, team_id: str, team_name: str) -> dict[str, Any]:
    row = dict(item)
    existing_bg = (row.get('bg_image') or '').strip()
    if not existing_bg:
        existing_bg = str((row.get('extra') or {}).get('bg_image') or '').strip()
    bg = (existing_bg if (row.get('extra') or {}).get('bg_image_source') == 'cms' else '') or team_bg_image(team_id, team_name) or existing_bg
    row['bg_image'] = bg
    extra = dict(row.get('extra') or {})
    extra['bg_image'] = bg
    row['extra'] = extra
    from cms.pages.entity_storefront_href import resolve_team_storefront_href

    row['href'] = resolve_team_storefront_href(team_id=team_id, team_name=team_name)
    return row


def _collect_team_refs(items: Iterable[dict[str, Any]]) -> list[tuple[str, str]]:
    refs: list[tuple[str, str]] = []
    for item in items:
        ref = item_entity_ref(item)
        if ref and ref[0] == 'team':
            title = str(item.get('title') or '')
            refs.append((ref[1], title))
    return refs


def enrich_team_card_list(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from cms.catalog.event_counts import enrich_cards_with_event_counts

    refs = _collect_team_refs(items)
    if not refs:
        return items

    bg_by_key = batch_team_bg_images(refs)
    patched: list[dict[str, Any]] = []
    for item in items:
        ref = item_entity_ref(item)
        if ref and ref[0] == 'team':
            team_id, team_name = ref[1], str(item.get('title') or '')
            row = dict(item)
            existing_bg = (row.get('bg_image') or '').strip() or str(
                (row.get('extra') or {}).get('bg_image') or ''
            ).strip()
            lookup = _team_card_lookup_key(team_id, team_name)
            bg = (existing_bg if (row.get('extra') or {}).get('bg_image_source') == 'cms' else '') or bg_by_key.get(lookup, '') or existing_bg
            row['bg_image'] = bg
            extra = dict(row.get('extra') or {})
            extra['bg_image'] = bg
            row['extra'] = extra
            patched.append(row)
        else:
            patched.append(item)
    from cms.pages.entity_storefront_href import apply_canonical_hrefs_to_cards

    patched = enrich_cards_with_event_counts(patched, default_unit='match')
    return apply_canonical_hrefs_to_cards(patched)


def enrich_section_team_cards(section_payload: dict[str, Any]) -> dict[str, Any]:
    from cms.catalog.card_fields import _normalize_card_like_dict

    payload = dict(section_payload)
    items = payload.get('items')
    if isinstance(items, list) and items:
        payload['items'] = enrich_team_card_list(items)
    extra = dict(payload.get('extra') or {})
    sidecards = extra.get('sidecards')
    if isinstance(sidecards, list):
        extra['sidecards'] = [_normalize_card_like_dict(card) for card in sidecards if isinstance(card, dict)]
    grouped = extra.get('items_by_tab')
    if isinstance(grouped, dict):
        extra['items_by_tab'] = {
            tab: enrich_team_card_list(list(rows or [])) for tab, rows in grouped.items()
        }
        payload['extra'] = extra
    children = payload.get('children')
    if isinstance(children, list) and children:
        payload['children'] = _enrich_team_nav_tree(children)
    return payload


def _enrich_team_nav_tree(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # Collect the complete tree once; querying each missing image extension per
    # team turns a sports menu into hundreds of database round trips.
    refs = []
    def collect(rows):
        for row in rows:
            extra = row.get('extra') or {}
            if extra.get('entity_type') == 'team' and extra.get('entity_id'):
                refs.append((str(extra['entity_id']), str(row.get('label') or row.get('title') or '')))
            collect(row.get('children') or [])
    collect(nodes)
    backgrounds = batch_team_bg_images(refs)
    from cms.pages.entity_storefront_href import resolve_team_storefront_href

    def patch(rows):
        result = []
        for node in rows:
            row = dict(node)
            extra = row.get('extra') or {}
            if extra.get('entity_type') == 'team' and extra.get('entity_id'):
                tid = str(extra['entity_id'])
                name = str(row.get('label') or row.get('title') or '')
                existing = row.get('bg_image') or extra.get('bg_image') or ''
                bg = (existing if extra.get('bg_image_source') == 'cms' else '') or backgrounds.get(_team_card_lookup_key(tid, name)) or existing
                row['bg_image'] = bg
                row['extra'] = {**extra, 'bg_image': bg}
                row['href'] = resolve_team_storefront_href(team_id=tid, team_name=name)
            if row.get('children'):
                row['children'] = patch(row['children'])
            result.append(row)
        return result
    return patch(nodes)
