"""Import available source pages, preserving admin edits and reporting every outcome."""
import json
import time
import subprocess
from pathlib import Path
from django.core.management.base import BaseCommand
from django.db import transaction
from cms.models import SitePage, PageSection
from cms.preserve import is_cms_preserved
from cms.pages.catalogs.tournament_entity import FIXED_TOURNAMENT_SECTION_KEYS
from cms.content.tournament_storefront_import import extract_storefront_pack
from cms.content.tournament_pack_apply import apply_storefront_sections
from cms.content.tournament_pack_registry import PACKS_DIR, _load_json_pack
from cms.content.tournament_page_copy import generic_tournament_section_defaults
from cms.public_cache import bump_public_cache

class Command(BaseCommand):
    help = 'Fetch each existing tournament source page; optional sections are source/admin only.'
    def add_arguments(self, parser):
        parser.add_argument('--slug', default='')
        parser.add_argument('--report', default='/tmp/tournament-import-report.json')
    def handle(self, *args, **options):
        pages = SitePage.objects.filter(page_type=SitePage.TYPE_ENTITY_DETAIL, extra__entity_kind='tournament').order_by('pk')
        if options['slug']:
            pages = pages.filter(slug=options['slug'])
        report = []
        for page in pages:
            source_slug = {'nations-league-tickets': 'uefa-nations-league-tickets', 'euro-2028-tickets': 'uefa-euro-tickets', 'ligue-1-tickets': 'ligue1-tickets', 'abu-dhabi-formula-1-tickets': 'abu-dhabi-f1-tickets', 'qatar-formula-1-tickets': 'qatar-f1-tickets', 'rugby-world-cup-2027-tickets': 'rugby-world-cup-tickets', 'athletics-track-field-summer-games-2028-tickets': 'athletics-track-&-field-summer-games-2028-tickets', 'flag-football-summer-games-2028-tickets': 'flag-football--summer-games-2028-tickets'}.get(page.slug, page.slug)
            url = f'https://www.1boxoffice.com/en/{source_slug}'
            pack = None
            result = {'slug': page.slug, 'url': url}
            try:
                response = subprocess.run(['curl', '--fail', '--location', '--silent', '--show-error', '--max-time', '20', url], capture_output=True, text=True, check=True)
                html = response.stdout
                pack = extract_storefront_pack(html, page.slug, url)
                result.update(status='imported', sections=len(pack['source_sections']))
            except Exception as exc:
                result.update(status='unavailable', reason=str(exc))
            with transaction.atomic():
                page.extra = {**(page.extra or {}), 'strict_tournament_content': True, 'storefront_template': 'tournament-v1'}
                page.save(update_fields=['extra', 'updated_at'])
                if pack:
                    (PACKS_DIR / f'{page.slug}.json').write_text(json.dumps(pack, ensure_ascii=False, indent=2) + '\n')
                    _load_json_pack.cache_clear()
                    apply_storefront_sections(page, pack)
                else:
                    # Keep previously verified imports and admin work on a transient source failure.
                    for section in page.sections.all():
                        if section.key in FIXED_TOURNAMENT_SECTION_KEYS or is_cms_preserved(section.extra):
                            continue
                        if (section.extra or {}).get('content_source') != 'storefront':
                            section.is_visible = False
                            section.save(update_fields=['is_visible', 'updated_at'])
                defaults = generic_tournament_section_defaults(page.title)
                for index, key in enumerate(FIXED_TOURNAMENT_SECTION_KEYS, 1):
                    spec = defaults.get(key, {})
                    section, _ = PageSection.objects.get_or_create(page=page, key=key, defaults={
                        'heading': spec.get('heading') or (page.title + ' Tickets' if key == 'hero' else key.replace('-', ' ').title()),
                        'extra': {'source': 'cms' if key == 'hero' else 'catalog', 'template_key': key},
                    })
                    section.sort_order = index * 10
                    section.is_visible = True
                    section.save(update_fields=['sort_order', 'is_visible', 'updated_at'])
                for index, section in enumerate(page.sections.exclude(key__in=FIXED_TOURNAMENT_SECTION_KEYS).order_by('sort_order', 'pk'), 7):
                    section.sort_order = index * 10
                    section.save(update_fields=['sort_order', 'updated_at'])
            report.append(result)
            Path(options['report']).write_text(json.dumps(report, indent=2))
            self.stdout.write(f'{page.slug}: {result["status"]} ({result.get("sections", result.get("reason"))})')
            self.stdout.flush()
            time.sleep(0.2)
        bump_public_cache()
        self.stdout.write(f'Finished {len(report)} tournaments; report: {options["report"]}')
