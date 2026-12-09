from __future__ import annotations

from django.core.management.base import BaseCommand

from cms.public_cache import bump_public_cache
from cms.content.entity_directories import seed_football_teams_directory
from cms.content.force import seed_force_context


class Command(BaseCommand):
    help = (
        'Seed / refresh the football teams directory CMS page (storefront /football-teams and /teams). '
        'Always overwrites section copy from the live 1BoxOffice teams page.'
    )

    def handle(self, *args, **options):
        with seed_force_context(True):
            page = seed_football_teams_directory()
        bump_public_cache()
        self.stdout.write(
            self.style.SUCCESS(
                f'Updated teams browse page (slug={page.slug}). API: /api/cms/teams/'
            )
        )
