from __future__ import annotations

from django.core.management.base import BaseCommand

from cms.public_cache import bump_public_cache
from cms.content.entity_directories import seed_football_tournaments_directory
from cms.content.force import seed_force_context


class Command(BaseCommand):
    help = (
        'Seed / refresh the football tournaments directory CMS page (storefront /football-tournaments). '
        'Same content as seed_cms → football-tournaments, but always overwrites section copy.'
    )

    def handle(self, *args, **options):
        with seed_force_context(True):
            page = seed_football_tournaments_directory()
        bump_public_cache()
        self.stdout.write(
            self.style.SUCCESS(
                f'Updated tournaments browse page (slug={page.slug}). API: /api/cms/tournaments/'
            )
        )
