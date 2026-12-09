"""Unpublish CMS pages that leak catalog hashes or fake Sports artists into schema.

Dry-run unless --apply.
"""
from __future__ import annotations

import re

from django.core.management.base import BaseCommand
from django.db import transaction

from cms.models import SitePage
from cms.public_cache import bump_public_cache


HEX = re.compile(r'^[0-9a-f]{16,}$', re.I)


def _is_hash_label(value: str) -> bool:
    bare = (value or '').strip().replace(' Tickets', '').replace('-tickets', '').strip()
    return bool(bare) and bool(HEX.match(bare.replace(' ', '')))


class Command(BaseCommand):
    help = 'Unpublish hash-titled / fake Sports artist pages that pollute JSON-LD. Dry-run unless --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        apply = options['apply']
        junk = []
        with transaction.atomic():
            for page in SitePage.objects.filter(
                page_type=SitePage.TYPE_ENTITY_DETAIL,
                is_published=True,
            ).iterator():
                extra = page.extra or {}
                kind = extra.get('entity_kind')
                title = page.title or ''
                slug = page.slug or ''
                subtitle = str(extra.get('subtitle') or '')
                reasons = []
                if _is_hash_label(title) or _is_hash_label(slug):
                    reasons.append('hash-title-or-slug')
                # Catalog noise: an "artist" literally named Sports with a hash slug.
                if kind == 'artist' and re.match(r'^sports?$', title.strip(), re.I) and re.search(r'[0-9a-f]{8,}', slug, re.I):
                    reasons.append('fake-sports-artist')
                if kind == 'tournament' and subtitle.strip().lower() == 'sports' and _is_hash_label(title):
                    reasons.append('hash-tournament')
                if not reasons:
                    continue
                junk.append((page.pk, page.slug, title, kind, ','.join(reasons)))
                if apply:
                    page.is_published = False
                    page.save(update_fields=['is_published', 'updated_at'])
            if apply:
                transaction.on_commit(bump_public_cache)
            else:
                transaction.set_rollback(True)

        verb = 'applied' if apply else 'dry-run'
        self.stdout.write(f'{verb}: unpublish {len(junk)} junk schema pages')
        for pk, slug, title, kind, reason in junk[:40]:
            self.stdout.write(f'  page {pk} [{kind}] /{slug} ({title}) — {reason}')
        if len(junk) > 40:
            self.stdout.write(f'  … {len(junk) - 40} more')
