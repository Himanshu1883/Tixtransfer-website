from django.core.management.base import BaseCommand
from api.models import Performer
from cms.models import SitePage
from cms.public_cache import bump_public_cache
from django.utils.text import slugify


class Command(BaseCommand):
    help = 'Fill missing catalogue performer backgrounds from existing CMS hero images; preserve admin artwork.'

    def handle(self, *args, **options):
        images = {}
        for page in SitePage.objects.filter(is_published=True, page_type='entity_detail').prefetch_related('sections'):
            extra = page.extra or {}
            if extra.get('entity_kind') not in ('artist', 'performer', 'tournament'):
                continue
            hero = next((s for s in page.sections.all() if s.key == 'hero' and s.is_visible and s.background_image_url), None)
            if hero:
                images[slugify(str(extra.get('title') or page.title).removesuffix(' Tickets'))] = hero.background_image_url
        updated = 0
        for performer in Performer.objects.filter(bg_image=''):
            url = images.get(slugify(performer.name.removesuffix(' Tickets')))
            if url:
                performer.bg_image = url
                performer.save(update_fields=['bg_image'])
                updated += 1
        bump_public_cache()
        self.stdout.write(f'Filled {updated} missing performer images from CMS; existing backgrounds preserved.')
