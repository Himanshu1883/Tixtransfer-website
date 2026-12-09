"""Populate missing Arabic CMS translations offline, preserving editor translations."""
import re
from functools import lru_cache
from html import escape
from html.parser import HTMLParser
from django.core.management.base import BaseCommand, CommandError
from cms.models import SitePage, PageSection, SectionItem, NavItem, NavMenu, LocaleString
from cms.translation import machine_translate, check_translation_backend


class Command(BaseCommand):
    help = 'Translate missing CMS display copy to Arabic offline. Default is a read-only count; use --apply.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--limit', type=int, default=0)

    def handle(self, *args, **options):
        models = [(SitePage, 'cms.site_page'), (PageSection, 'cms.page_section'),
                  (SectionItem, 'cms.section_item'), (NavItem, 'cms.nav_item'), (NavMenu, 'cms.nav_menu')]
        fields = {'title', 'heading', 'subheading', 'body', 'cta_label', 'subtitle', 'badge', 'label', 'description', 'seo_title', 'seo_description'}
        existing = set(LocaleString.objects.filter(locale='ar').exclude(value='').values_list('object_type', 'object_id', 'field_name'))
        pending = []
        for model, kind in models:
            names = fields & {f.name for f in model._meta.fields}
            for row in model.objects.only('pk', *names).iterator(chunk_size=200):
                for name in sorted(names):
                    value = getattr(row, name, '')
                    if value and re.search('[A-Za-z]', value) and (kind, str(row.pk), name) not in existing:
                        pending.append((kind, str(row.pk), name, value))
        self.stdout.write(f'Missing Arabic CMS fields: {len(pending)}')
        if not options['apply']:
            return
        check_translation_backend()

        @lru_cache(maxsize=5000)
        def translate(value):
            if not re.search('[A-Za-z]', value) or re.fullmatch(r'\s*(https?://\S+|\S+@\S+)\s*', value):
                return value
            result = machine_translate(value, 'ar')
            if result == value or not re.search('[\u0600-\u06ff]', result):
                raise CommandError('Translation provider did not return Arabic. Progress is saved; rerun to resume.')
            return result

        class Markup(HTMLParser):
            def __init__(self):
                super().__init__(convert_charrefs=False)
                self.parts = []
                self.skip = 0
            def handle_starttag(self, tag, attrs):
                self.parts.append(self.get_starttag_text())
                if tag in ('script', 'style', 'code', 'pre'): self.skip += 1
            def handle_endtag(self, tag):
                self.parts.append(f'</{tag}>')
                if tag in ('script', 'style', 'code', 'pre'): self.skip = max(0, self.skip - 1)
            def handle_startendtag(self, tag, attrs): self.parts.append(self.get_starttag_text())
            def handle_data(self, data): self.parts.append(data if self.skip else escape(translate(data), quote=False))
            def handle_entityref(self, name): self.parts.append(f'&{name};')
            def handle_charref(self, name): self.parts.append(f'&#{name};')
            def handle_comment(self, data): self.parts.append(f'<!--{data}-->')

        count = 0
        for kind, pk, field, value in pending[:options['limit'] or None]:
            if re.search(r'<[A-Za-z][^>]*>', value):
                parser = Markup(); parser.feed(value); parser.close(); result = ''.join(parser.parts)
            else:
                result = translate(value)
            LocaleString.objects.update_or_create(object_type=kind, object_id=pk, field_name=field,
                locale='ar', defaults={'value': result})
            count += 1
        self.stdout.write(self.style.SUCCESS(f'Translated {count} CMS fields.'))
