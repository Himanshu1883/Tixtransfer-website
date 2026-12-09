"""Install the user-supplied Ed Sheeran editorial design without sample fixtures."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from cms.models import SitePage, PageSection, SectionItem
from cms.public_cache import bump_public_cache
from cms.cache_invalidation import storefront_page_scope


class Command(BaseCommand):
    help = 'Import Ed Sheeran reference sections once; preserves subsequent CMS edits. Dry run by default.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--slug', default='ed-sheeran-tickets', choices=['ed-sheeran', 'ed-sheeran-tickets'])

    def handle(self, *args, **options):
        page = SitePage.objects.filter(slug=options['slug'], page_type=SitePage.TYPE_ENTITY_DETAIL,
                                       extra__entity_kind__in=['artist', 'performer']).first()
        if not page:
            raise CommandError('Requested performer CMS page not found.')
        if (page.extra or {}).get('performer_reference_version') == 3:
            self.stdout.write('Already imported; existing CMS edits preserved.')
            return
        data = json.loads((Path(__file__).resolve().parents[2] / 'content/ed_sheeran_reference_design.json').read_text())
        self.stdout.write(f"Target: {page.slug}. Import editorial layout only; catalogue, prices and hero facts remain dynamic.")
        if not options['apply']:
            return
        with transaction.atomic():
            source = PageSection.objects.filter(page__slug='music-show-tickets', key='reviews', is_visible=True).first()
            if source:
                review, created = PageSection.objects.get_or_create(page=page, key='reviews', defaults={
                    'heading': source.heading, 'subheading': source.subheading, 'body': source.body,
                    'cta_label': source.cta_label, 'cta_href': source.cta_href, 'extra': source.extra,
                    'is_visible': True, 'sort_order': 55})
                if created:
                    for item in source.items.all():
                        fields = {field.name: getattr(item, field.name) for field in SectionItem._meta.fields
                                  if field.name not in ('id', 'section', 'created_at', 'updated_at')}
                        SectionItem.objects.create(section=review, **fields)
            hero = page.sections.filter(key='hero').first()
            if hero and not hero.subheading:
                hero.subheading = 'Loop Tour'
                hero.save(update_fields=['subheading', 'updated_at'])
            order = ['hero', 'upcoming-events']
            keep = set(order)
            specs = [item for spec in data['sections'] for item in ([data['benefits'], spec] if spec['kind'] == 'trust' else [spec])]
            for spec in specs:
                if spec['kind'] == 'trust':
                    for key in ('reviews', 'source-why-us'):
                        if page.sections.filter(key=key).exists():
                            order.append(key)
                            keep.add(key)
                    spec = {'id': 'faq', 'kind': 'faq', 'h': data['faqH'], 'ey': 'FAQ',
                            'toc': 'FAQ', 'faqs': data['faqs'], 'post': data['faqAfter']}
                key = 'reference-' + spec['id']
                order.append(key)
                keep.add(key)
                PageSection.objects.get_or_create(page=page, key=key, defaults={
                    'heading': spec.get('h', ''), 'subheading': spec.get('ey', ''),
                    'body': '\n\n'.join(p.get('x', '') for p in spec.get('pre', [])),
                    'sort_order': len(order) * 10, 'is_visible': True,
                    'extra': {'source': 'cms', 'layout': 'rich_text', 'reference_design': spec,
                              'navigation_label': spec.get('toc') or spec.get('h', '')}})
            if 'reviews' in order and 'reference-benefits' in order:
                order.remove('reference-benefits')
                order.insert(order.index('reviews') + 1, 'reference-benefits')
            tail = ['performer-source-related-pages', 'related-performers', 'browse-categories']
            order.extend(tail)
            keep.update(tail)
            previous = {s.key: s.is_visible for s in page.sections.all()}
            page.sections.exclude(key__in=keep).update(is_visible=False)
            page.extra = {**(page.extra or {}), 'section_order': order, 'layout_order_mode': 'reference',
                          'contents_label': (page.extra or {}).get('contents_label', 'On this page'), 'performer_reference_imported': True, 'performer_reference_version': 3, 'performer_reference_previous_visibility': (page.extra or {}).get('performer_reference_previous_visibility', previous),
                          'storefront_design': {'hero_base': data['theme']['base'], 'hero_accent': data['theme']['accent'],
                                                'section_gap': 88, **(page.extra or {}).get('storefront_design', {})}}
            page.save(update_fields=['extra', 'updated_at'])
        bump_public_cache(scope=storefront_page_scope(page))
        self.stdout.write('Imported. All editorial sections and colors remain editable in CMS.')
