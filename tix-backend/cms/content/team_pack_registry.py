"""Load source-attributed editorial packs for team storefront pages."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from django.utils.text import slugify

PACKS_DIR = Path(__file__).resolve().parent / 'team_packs'


@lru_cache(maxsize=512)
def _load(slug: str) -> dict[str, Any] | None:
    path = PACKS_DIR / f'{slug}.json'
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def _aliases() -> dict[str, str]:
    return json.loads(PACKS_DIR.with_name('team_pack_aliases.json').read_text(encoding='utf-8'))


def find_team_source_record(page_slug: str, title: str = '') -> dict[str, Any] | None:
    page_slug = page_slug.removeprefix('uefa-nations-league-')
    for candidate in dict.fromkeys((page_slug, page_slug.removesuffix('-tickets'),
                                    slugify(title).removesuffix('-tickets'))):
        if not candidate or Path(candidate).name != candidate:
            continue
        pack = _load(candidate)
        if pack:
            return pack
        canonical = _aliases().get(candidate)
        if canonical:
            return _load(canonical)
    return None


def get_team_storefront_pack(page_slug: str, title: str = '') -> dict[str, Any] | None:
    pack = find_team_source_record(page_slug, title)
    return pack if pack and pack['source'].get('editorial_status') == 'available' else None
