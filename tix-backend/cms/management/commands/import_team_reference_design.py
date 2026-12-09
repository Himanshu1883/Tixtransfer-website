"""Import the requested Arsenal design's editorial content; never touches catalogue rows."""
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from cms.models import SitePage, PageSection
from cms.public_cache import bump_public_cache
from cms.cache_invalidation import storefront_page_scope

class Command(BaseCommand):
    help = 'Install the supplied Arsenal editorial layout. Dry run unless --apply is passed.'
    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument(
            '--slug', choices=('arsenal', 'arsenal-tickets'),
            help='Exact CMS page slug to update; required when both Arsenal records exist.',
        )
    def handle(self, *args, **options):
        pages = SitePage.objects.filter(
            slug__in=('arsenal', 'arsenal-tickets'),
            page_type=SitePage.TYPE_ENTITY_DETAIL,
            extra__entity_kind='team',
        ).order_by('pk')
        if options['slug']:
            pages = pages.filter(slug=options['slug'])
        candidates = list(pages)
        if not candidates:
            raise CommandError('Arsenal team page not found for the requested slug.')
        if len(candidates) > 1:
            names = ', '.join(f'{page.slug} (id={page.pk})' for page in candidates)
            raise CommandError(
                f'Multiple Arsenal CMS pages exist: {names}. '
                'Use --slug to select the record served by the storefront. No changes made.'
            )
        page = candidates[0]
        visible_references = sum(
            bool((section.extra or {}).get('reference_design'))
            for section in page.sections.filter(is_visible=True)
        )
        self.stdout.write(
            f'Target CMS page: {page.slug} (id={page.pk}, published={page.is_published}); '
            f'{visible_references} visible reference sections before import.'
        )
        data = json.loads((Path(__file__).resolve().parents[2] / 'content/arsenal_reference_design.json').read_text())
        self.stdout.write(f"{len(data['sections'])} editorial sections for {page.slug}; catalogue and hero unchanged.")
        if not options['apply']:
            return
        with transaction.atomic():
            order=['hero','popular-fixtures','upcoming-events','live-team-prices']
            keep=set(order)|{'reviews','source-why-us','source-where-arsenal-compete-this-season','source-arsenal-home-fixtures','source-arsenal-away-fixtures'}
            for i, spec in enumerate(data['sections']):
                if spec['kind']=='trust':
                    order.extend(['reviews','source-why-us','reference-faq'])
                    continue
                key='reference-'+spec['id']; keep.add(key); order.append(key)
                # Existing records belong to the editor after the first import.
                PageSection.objects.get_or_create(page=page,key=key,defaults={
                    'heading':spec.get('h',''),'subheading':spec.get('ey',''),
                    'body':'\n\n'.join(p.get('x','') for p in spec.get('pre',[])),
                    'sort_order':200+i*10,'is_visible':True,
                    'extra':{'source':'cms','layout':'rich_text','navigation_label':spec.get('toc') or spec.get('h',''), 'reference_design':spec}})
            keep.add('reference-faq')
            PageSection.objects.get_or_create(page=page,key='reference-faq',defaults={'heading':'Quick Answers Before You Buy','subheading':'FAQ','sort_order':335,'is_visible':True,'extra':{'source':'cms','reference_design':{'id':'faq','kind':'faq','faqs':data['faqs'],'post':data['faqAfter']},'navigation_label':'FAQ'}})
            # Save visibility in metadata so the pre-import configuration remains recoverable.
            previous={s.key:s.is_visible for s in page.sections.all()}
            page.sections.exclude(key__in=keep).update(is_visible=False)
            order.extend(['source-where-arsenal-compete-this-season','source-arsenal-home-fixtures','source-arsenal-away-fixtures'])
            page.extra={**(page.extra or {}),'section_order':order,'layout_order_mode':'reference','reference_design_imported':True,'reference_previous_visibility':(page.extra or {}).get('reference_previous_visibility',previous)}
            page.save(update_fields=['extra','updated_at'])
        bump_public_cache(scope=storefront_page_scope(page))
        self.stdout.write('Editorial layout imported; future edits remain owned by the CMS.')
