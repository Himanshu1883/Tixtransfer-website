import json
import gzip
import re
from pathlib import Path
from collections import defaultdict
from django.core.management.base import BaseCommand
from cms.models import SitePage
from cms.seo_routes import normalize_path, route_registry
from cms.public_arabic_audit import is_bracket_slot


class Command(BaseCommand):
    help = 'Map crawled Arabic metadata to current CMS routes; export unambiguous translation pairs for fill_missing_arabic. No writes to CMS.'

    def add_arguments(self, parser):
        parser.add_argument('--source', type=Path, required=True)
        parser.add_argument('--output', type=Path, required=True)
        parser.add_argument('--report', type=Path, required=True)
        parser.add_argument('--pair-cache', type=Path, help='Resume previously validated source pairs.')
        parser.add_argument('--workers', type=int, default=1, choices=range(1, 5))
        parser.add_argument('--html-dir', type=Path, help='Build exact bilingual pairs from matching raw snapshots, without database access.')

    def handle(self, *args, **options):
        source = json.loads(options['source'].read_text())
        if options['html_dir']:
            from cms.arabic_source_pairs import build_source_pairs
            from cms.content.team_source_snapshot import write_json
            pack = build_source_pairs(source, options['html_dir'], cache=options['pair_cache'], workers=options['workers'], progress=lambda message: (self.stdout.write(message), self.stdout.flush()))
            report = {key: pack.pop(key) for key in ('pages', 'conflicts', 'pending_urls', 'errors')}
            report['pairs'] = len(pack['pairs'])
            bundle = {key: value for key, value in pack.items() if key not in ('pairs', 'evidence')}
            bundle.update(version=2, entries=[{'english': en, 'arabic': ar, 'evidence': pack['evidence'][en]}
                                              for en, ar in sorted(pack['pairs'].items())])
            raw = (json.dumps(bundle, ensure_ascii=False, sort_keys=True) + '\n').encode()
            path = options['output']
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix('.tmp')
            temporary.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0) if path.suffix == '.gz' else raw)
            temporary.replace(path)
            write_json(options['report'], report)
            self.stdout.write(f"{len(pack['pairs'])} verified source pairs; {len(report['pages'])} pages; {len(report['conflicts'])} ambiguous strings excluded.")
            return
        registry = route_registry()['by_path']
        pages = SitePage.objects.in_bulk()
        candidates = defaultdict(set)
        report = {'matched': [], 'unmatched': [], 'conflicts': [], 'pending_source_urls': source.get('pending_urls', [])}
        for url, data in source['pages'].items():
            page = pages.get(registry.get(normalize_path(url)))
            if page is None:
                report['unmatched'].append(url)
                continue
            fields = {'seo_title': data.get('seo_title'), 'seo_description': data.get('seo_description')}
            if len(data.get('headings', [])) == 1:
                fields['title'] = data['headings'][0]
            accepted = []
            for field, translation in fields.items():
                original = getattr(page, field, '')
                if original and not is_bracket_slot(original) and translation and re.search(r'[\u0600-\u06ff]', translation):
                    candidates[original].add(translation)
                    accepted.append(field)
            report['matched'].append({'source_url': url, 'page_slug': page.slug, 'fields': accepted})
        pairs = {}
        for original, translations in candidates.items():
            if len(translations) == 1:
                pairs[original] = next(iter(translations))
            else:
                report['conflicts'].append({'source': original, 'translations': sorted(translations)})
        for path, data in ((options['output'], pairs), (options['report'], report)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        self.stdout.write(f'{len(pairs)} translation pairs; {len(report["matched"])} matched routes; {len(report["unmatched"])} unmatched; {len(report["conflicts"])} conflicts. Review before import.')
