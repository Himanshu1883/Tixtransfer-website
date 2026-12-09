"""SEO task 17: list pages whose saved title, SEO title or SEO description still holds placeholder
text (e.g. "Music & Show Tickets 123"), so an editor can correct them. Read only.

    python manage.py find_placeholder_text
"""
from django.core.management.base import BaseCommand

from cms.models import SitePage
from cms.placeholder_text import placeholder_in


class Command(BaseCommand):
    help = 'List CMS pages with placeholder text in their title or SEO fields (read only).'

    def handle(self, *args, **options):
        found = 0
        for page in SitePage.objects.order_by('slug').iterator():
            seo = (page.extra or {}).get('seo') if isinstance(page.extra, dict) else None
            seo = seo if isinstance(seo, dict) else {}
            fields = {'title': page.title, 'seo_title': page.seo_title, 'seo_description': page.seo_description,
                      'extra.seo.title': seo.get('title'), 'extra.seo.description': seo.get('description')}
            for name, value in fields.items():
                marker = placeholder_in(value)
                if marker:
                    found += 1
                    self.stdout.write(f'{page.pk}\t{page.slug}\t{name}\t"{marker}"\t{(value or "")[:120]}')
        self.stdout.write(self.style.WARNING(f'{found} field(s) with placeholder text.') if found else self.style.SUCCESS('No placeholder text found.'))
