"""Load image_scraper manifest.json and resolve legacy / flat image paths."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.conf import settings

VERCEL_ASSETS_PREFIX = 'https://1boxoffice.vercel.app/assets/'


def images_root() -> Path:
    return Path(settings.SITE_IMAGES_ROOT).resolve()


def _asset_key_from_source(source: str) -> str | None:
    source = (source or '').strip()
    if not source:
        return None
    for prefix in ('src/assets/', '@/assets/', '/assets/'):
        if source.startswith(prefix):
            return source[len(prefix) :].lstrip('/')
    if source.startswith('http://') or source.startswith('https://'):
        path = urlparse(source).path or ''
        if '/assets/' in path:
            return unquote(path.split('/assets/', 1)[1])
    return None


def _dest_sort_key(dest: str) -> tuple:
    name = Path(dest).name
    if dest == f'shared/{name}':
        return (0, dest)
    if dest == name:
        return (1, dest)
    if dest.startswith('branding/'):
        return (2, dest)
    if '/hero/' in dest:
        return (3, dest)
    if dest.startswith('homepage/'):
        return (4, dest)
    return (5, dest)


@lru_cache(maxsize=1)
def manifest_maps() -> tuple[dict[str, str], dict[str, list[str]], dict[str, str]]:
    """
    Returns (by_source, by_basename, by_asset_key).

    by_source: exact source string → dest path under site_images/
    by_basename: filename → candidate dest paths (may be multiple)
    by_asset_key: Vite /assets/foo.jpg → preferred dest
    """
    manifest_path = images_root() / 'manifest.json'
    if not manifest_path.is_file():
        return {}, {}, {}

    data = json.loads(manifest_path.read_text(encoding='utf-8'))
    by_source: dict[str, str] = {}
    by_basename: dict[str, list[str]] = {}
    by_asset_key: dict[str, str] = {}

    for entry in data.get('entries', []):
        dest = (entry.get('dest') or '').strip().replace('\\', '/')
        if not dest:
            continue
        source = (entry.get('source') or '').strip()
        if source:
            existing = by_source.get(source)
            if existing is None or _dest_sort_key(dest) < _dest_sort_key(existing):
                by_source[source] = dest
        base = Path(dest).name
        by_basename.setdefault(base, []).append(dest)
        asset_key = _asset_key_from_source(source)
        if asset_key:
            existing = by_asset_key.get(asset_key)
            if existing is None:
                by_asset_key[asset_key] = dest
            else:
                if _dest_sort_key(dest) < _dest_sort_key(existing):
                    by_asset_key[asset_key] = dest

    for base, paths in by_basename.items():
        paths.sort(key=_dest_sort_key)
    return by_source, by_basename, by_asset_key


def pick_dest_for_name(name: str) -> str | None:
    """Map a flat /images/<name> request to the best on-disk dest path."""
    name = name.replace('\\', '/').lstrip('/')
    if not name or '..' in Path(name).parts:
        return None
    root = images_root()
    if (root / name).is_file():
        return name

    by_source, by_basename, by_asset_key = manifest_maps()
    base = Path(name).name
    if name in by_asset_key:
        return by_asset_key[name]
    candidates = by_basename.get(base, [])
    for dest in candidates:
        if (root / dest).is_file():
            return dest
    return None


def clear_manifest_cache() -> None:
    manifest_maps.cache_clear()
