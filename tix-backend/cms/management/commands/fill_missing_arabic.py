from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import re
from time import perf_counter
from functools import lru_cache
from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify
from api.models import User
from cms.arabic_display import LABELS, translate_html_text
from cms.public_arabic_audit import needs_arabic, is_bracket_slot
from cms.bilingual import (BilingualForm, EXTRA_TRANSLATION, cleared_fields, decode_extra,
    fields_for, path_key, save_arabic_seed_page, save_arabic_seed_shared, translation_state, version)
from cms.editorial import authorise, EditorialError, page_rows
from cms.i18n import fetch_catalog_name_map, localize_display_label
from cms.management.commands.import_legacy_arabic import translation_pairs, normalized_pairs, normalize_copy
from cms.models import LocaleString, SitePage
from cms.public_cache import bump_public_cache
from cms.translation_review import OBJECT_TYPES, translation_qa


class Command(BaseCommand):
    help = 'Fill missing Arabic, including nested CMS labels. Dry run unless --apply; English and existing Arabic are preserved.'

    def add_arguments(self, parser):
        parser.add_argument('--source', type=Path, help='Legacy export directory containing manifest.json')
        parser.add_argument('--storefront-source', nargs='?', type=Path, const=Path(__file__).resolve().parents[2] / 'locale_data/ar/storefront-source.json.gz', help='Import verified English/Arabic source snapshots; defaults to the bundled pack.')
        parser.add_argument('--translations', type=Path, help='JSON object mapping exact English strings to Arabic')
        parser.add_argument('--report', type=Path, required=True, help='JSON coverage report, including untranslated source text')
        selection = parser.add_mutually_exclusive_group()
        selection.add_argument('--page-id', type=int, action='append', help='Limit to specified page(s); default is all pages')
        selection.add_argument('--page-slug', action='append', help='Limit to exact CMS page slug(s), portable across databases')
        parser.add_argument('--include-supplied-shared', action='store_true',
                            help='Also save shared display/name translations from --translations only, including when pages are selected')
        parser.add_argument('--export-translations', type=Path, help='Export unambiguous exact source pairs for reuse with --translations on another server.')
        parser.add_argument('--pages-only', action='store_true', help='Skip shared generated labels/names; page selectors also skip shared data unless --include-supplied-shared is used.')
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--publish', action='store_true', help='With --apply, publish complete Arabic pages, including refreshed approved releases. Publication validates the full public payload.')
        parser.add_argument('--publish-only', action='store_true', help='With --apply --publish, retry publication of already saved translations without repeating field repair. Full public Arabic validation still runs.')
        parser.add_argument('--published-only', action='store_true', help='Process only published CMS pages; leave drafts unchanged.')
        parser.add_argument('--source-articles', type=Path, help='Import native Arabic source articles instead of pairing structurally different English paragraphs.')
        parser.add_argument('--overwrite-source', action='store_true', help='Restore verified storefront Arabic for matching English fields; requires --storefront-source. Intentional blanks remain protected.')
        parser.add_argument('--repair-incomplete', action='store_true', help='Also replace saved Arabic containing Latin prose when a complete, QA-valid translation of the current English source is available. Also restores bracket identifiers such as 2B. Preserves other complete Arabic and intentional blanks.')
        parser.add_argument('--fail-on-missing', action='store_true', help='Return a failing exit status if source fields remain unmatched or fail QA.')
        parser.add_argument('--skip-cache-invalidation', action='store_true',
                            help='Save translations without reaching Redis; refresh CMS cache separately on the application server.')
        actor = parser.add_mutually_exclusive_group()
        actor.add_argument('--actor-id', help='Active Admin or Marketing user ID for audit attribution')
        actor.add_argument('--actor-email', help='Active Admin or Marketing email for audit attribution')

    def handle(self, *args, **options):
        started = perf_counter()
        self.stdout.write('Loading and validating Arabic translation sources.')
        self.stdout.flush()
        actor = None
        supplied = {}
        storefront_pairs = {}
        selected = bool(options['page_id'] or options['page_slug'])
        articles = {}
        if options['source_articles']:
            from cms.arabic_articles import load_articles
            try:
                articles = load_articles(options['source_articles'])
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise CommandError(f'Cannot read Arabic source articles: {exc}') from exc
        if options['publish'] and not options['apply']:
            raise CommandError('--publish requires --apply.')
        if options['publish_only'] and not (options['apply'] and options['publish']):
            raise CommandError('--publish-only requires --apply --publish.')
        if options['publish'] and options['skip_cache_invalidation']:
            raise CommandError('--publish cannot be combined with --skip-cache-invalidation.')
        if options['overwrite_source'] and not options['storefront_source']:
            raise CommandError('--overwrite-source requires --storefront-source.')
        if options['include_supplied_shared'] and (not options['translations'] or options['pages_only']):
            raise CommandError('--include-supplied-shared requires --translations and cannot be combined with --pages-only.')
        if options['page_slug']:
            requested = set(options['page_slug'])
            found = set(SitePage.objects.filter(slug__in=requested).values_list('slug', flat=True))
            if requested - found:
                raise CommandError('CMS page slug(s) not found: ' + ', '.join(sorted(requested - found)))
        if options['apply']:
            if not options['actor_id'] and not options['actor_email']:
                raise CommandError('--apply requires --actor-id or --actor-email for audit attribution.')
            try:
                lookup = {'pk': options['actor_id']} if options['actor_id'] else {'email__iexact': options['actor_email']}
                users = list(User.objects.filter(**lookup)[:2])
                if len(users) != 1:
                    raise EditorialError('Choose one existing active Admin or Marketing user.')
                actor = authorise(users[0])
            except (EditorialError, ValueError) as exc:
                raise CommandError(str(exc)) from exc
        seed_path = Path(__file__).resolve().parents[2] / 'locale_data/ar/content_seed.json.gz'
        try:
            seed = json.loads(gzip.decompress(seed_path.read_bytes()))
            pairs = dict(seed['pairs'])
        except (OSError, ValueError, KeyError) as exc:
            raise CommandError(f'Cannot read the bundled Arabic seed: {exc}') from exc
        for pack_name in ('navigation_display', 'footer_display', 'catalog_labels', 'champions_league', 'premier_league', 'release_labels', 'recovered_content', 'common_sections'):
            pack_path = seed_path.parent / f'{pack_name}.json'
            pack = json.loads(pack_path.read_text(encoding='utf-8'))
            pairs.update(pack.get('labels', {}))
        pairs.update(json.loads((seed_path.parent / 'sell-venues-cities-seed.json').read_text(encoding='utf-8')))
        pairs.update(json.loads((seed_path.parent / 'sitewide-followup-seed.json').read_text(encoding='utf-8')))
        pairs.update(json.loads((seed_path.parent / 'arabic-all-cms-seed.json').read_text(encoding='utf-8')))
        pairs.update(json.loads((seed_path.parent / 'uat-requested-pages-partial.json').read_text(encoding='utf-8')))
        from cms.arabic_source_pairs import load_source_pairs
        pairs.update({en: ar for en, ar in load_source_pairs(seed_path.parent / 'sandbox-source-pairs.json.gz').items()
                      if not needs_arabic(ar)})
        pairs.update(json.loads((seed_path.parent / 'sandbox-ui-seed.json').read_text(encoding='utf-8')))
        pairs.update(LABELS)
        pairs.update(json.loads((Path(__file__).resolve().parents[2] / 'locale_data/ar/editor_labels.json').read_text(encoding='utf-8')))
        source_report = {'bundled_pairs': len(seed['pairs']), 'seed_version': seed['version'],
                         'baseline_included': not bool(options['storefront_source'])}
        if options['source_articles']:
            source_report.update(article_file=options['source_articles'].name,
                article_sha256=hashlib.sha256(options['source_articles'].read_bytes()).hexdigest(),
                article_pages=len(articles))
        try:
            if options['source']:
                legacy, legacy_report = translation_pairs(options['source'])
                source_report['legacy'] = legacy_report
                pairs.update(legacy)
            if options['storefront_source']:
                from cms.arabic_source_pairs import load_source_pairs
                storefront_pairs = load_source_pairs(options['storefront_source'])
                pairs = dict(storefront_pairs)  # Source mode never imports unverified baseline translations.
                source_report.update(storefront_pairs=len(storefront_pairs), storefront_file=options['storefront_source'].name,
                                     storefront_sha256=hashlib.sha256(options['storefront_source'].read_bytes()).hexdigest())
            if options['translations']:
                supplied_raw = options['translations'].read_bytes()
                supplied = json.loads(supplied_raw)
                if not isinstance(supplied, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in supplied.items()):
                    raise CommandError('Translations must be a JSON object of English-to-Arabic strings.')
                pairs.update(supplied)
                source_report.update(supplied_pairs=len(supplied),
                    translations_file=options['translations'].name,
                    translations_sha256=hashlib.sha256(supplied_raw).hexdigest())
            source_report['effective_pairs'] = len(pairs)
            normalized = normalized_pairs(pairs)
            # Fail before writes if the report cannot be created. Never overwrite an input file.
            report_path = options['report'].resolve()
            inputs = [*[p.resolve() for p in seed_path.parent.glob('*') if p.is_file()], *[p.resolve() for p in [options['translations'], options['storefront_source'], options['source_articles']] if p]]
            export_path = options['export_translations'].resolve() if options['export_translations'] else None
            if export_path and (export_path == report_path or export_path in inputs or (options['source'] and export_path.is_relative_to(options['source'].resolve()))):
                raise CommandError('Export must differ from the report and translation source files.')
            if export_path and not export_path.parent.is_dir():
                raise CommandError('The export directory does not exist.')
            if report_path in inputs or (options['source'] and report_path.is_relative_to(options['source'].resolve())):
                raise CommandError('Write the report outside the translation source files.')
            with report_path.open('w', encoding='utf-8') as stream:
                stream.write('{"status":"running"}\n')
        except (OSError, ValueError, KeyError) as exc:
            raise CommandError(str(exc)) from exc
        candidates = defaultdict(set)
        for english, arabic in pairs.items():
            if len(english) <= 200 and '<' not in english and '\n' not in english:
                candidates[slugify(english)].add(arabic)
        names = {key: next(iter(values)) for key, values in candidates.items() if key and len(values) == 1}
        if not options['storefront_source']:
            names.update(fetch_catalog_name_map('ar'))
        exact = dict(LocaleString.objects.filter(locale='ar', object_type='cms.display_text', field_name='label').values_list('object_id', 'value'))
        report = {'mode': 'apply' if options['apply'] else 'dry_run', 'source': source_report,
                  'pages': 0, 'matched_fields': 0, 'applied_fields': 0, 'preserved_fields': 0,
                  'unmatched': [], 'rejected': [], 'conflicts': [], 'page_coverage': [],
                  'repair_incomplete': options['repair_incomplete'], 'overwrite_source': options['overwrite_source'],
                  'publish_only': options['publish_only'], 'published_only': options['published_only'],
                  'source_articles': [],
                  'scope': 'selected_pages' if selected else 'all_stored_cms_pages',
                  'selected_slugs': options['page_slug'] or [],
                  'shared': {'included': options['include_supplied_shared'] or (not options['pages_only'] and not selected and not options['publish_only']),
                             'source': 'supplied_only' if options['include_supplied_shared'] else ('storefront_only' if options['storefront_source'] else 'all_pairs'), 'matched': 0, 'applied': 0, 'rejected': []}}
        export_candidates = defaultdict(set)
        if export_path:
            for english, arabic in pairs.items(): export_candidates[english].add(arabic)
        pages = SitePage.objects.order_by('pk')
        if options['page_id']: pages = pages.filter(pk__in=options['page_id'])
        if options['page_slug']: pages = pages.filter(slug__in=options['page_slug'])
        if options['published_only']: pages = pages.filter(is_published=True)
        self.stdout.write(f"Starting {'publication preparation' if options['publish_only'] else 'translation repair'} for selected CMS pages.")
        self.stdout.flush()
        source_normalized = normalized_pairs(storefront_pairs)
        def source_verified(english, target):
            return bool(target and source_normalized.get(normalize_copy(english)) == target)

        @lru_cache(maxsize=50000)
        def resolve_text(english):
            direct = pairs.get(english.strip()) or normalized.get(normalize_copy(english)) or exact.get(hashlib.sha256(english.encode()).hexdigest())
            if options['storefront_source']:
                direct = pairs.get(english.strip()) or normalized.get(normalize_copy(english))
            target = direct or (english if options['storefront_source'] else localize_display_label(english, 'ar', names))
            if not direct and target == english and re.search(r'<[A-Za-z][^>]*>', english):
                target = translate_html_text(english, lambda text: resolve_text(text)[0])
            return target, bool(direct)

        @lru_cache(maxsize=50000)
        def check_pair(english, target):
            source = {'object_type': 'cms.display_text', 'object_id': 'seed', 'field': 'label', 'value': english}
            return translation_qa([source], [{**source, 'value': target}])

        try:
            for page in pages.iterator(chunk_size=100):
                report['pages'] += 1
                if options['publish_only']:
                    report['page_coverage'].append({'page_id': page.pk, 'slug': page.slug,
                        'page_type': page.page_type, 'entity_kind': (page.extra or {}).get('entity_kind', ''),
                        'matched': 0, 'applied': 0, 'missing': 0, 'translation_check': 'deferred_to_publication'})
                    continue
                from cms.arabic_articles import article_covers_row, article_for, save_article, source_article_for_page
                article = source_article_for_page(page, articles)
                if article:
                    changed = save_article(page.pk, article, actor) if options['apply'] else False
                    report['source_articles'].append({'page_id': page.pk, 'slug': page.slug,
                        'source_url': article['source_url'], 'sha256': article['sha256'],
                        'sections': len(article['sections']), 'applied': changed})
                page_summary = {'page_id': page.pk, 'slug': page.slug, 'page_type': page.page_type,
                    'entity_kind': (page.extra or {}).get('entity_kind', ''), 'matched': 0, 'applied': 0, 'missing': 0}
                missing_before = len(report['unmatched']) + len(report['rejected']) + len(report['conflicts'])
                rows = page_rows(page)
                translations = translation_state(rows)
                article = article or article_for(page.pk, translations)
                rev = version(rows, translations)
                page_forms = []
                for key, row in rows.items():
                    kind, pk = key
                    object_type = OBJECT_TYPES[kind]
                    entries = fields_for(kind, row, translations, {})
                    nested = decode_extra(translations.get((object_type, pk, EXTRA_TRANSLATION)))
                    cleared = cleared_fields(translations, object_type, pk)
                    data = {'revision': rev, 'reason': 'Fill missing Arabic from existing translations and exact source pairs', 'accept_warnings': 'on'}
                    matched = 0
                    for index, entry in enumerate(entries):
                        english, arabic = entry['english'], entry['arabic']
                        data[f'en_{index}'], data[f'ar_{index}'] = english, arabic
                        if article and article_covers_row(article, kind, row, entry['field'], entry['path']):
                            continue
                        explicitly_empty = (entry['path'] is not None and nested.get(path_key(entry['path'])) == '') or (entry['path'] is None and entry['field'] in cleared)
                        identifier_repair = is_bracket_slot(english) and bool(arabic.strip()) and arabic.strip() != english.strip()
                        repair = bool(options['repair_incomplete'] and arabic.strip() and (needs_arabic(arabic) or identifier_repair) and not explicitly_empty)
                        source_target = source_normalized.get(normalize_copy(english))
                        restore_source = bool(options['overwrite_source'] and source_target and source_target != arabic and not explicitly_empty)
                        if (arabic.strip() and not repair and not restore_source) or explicitly_empty:
                            if export_path and arabic.strip() and english.strip() and re.search('[\u0600-\u06ff]', arabic):
                                export_candidates[english].add(arabic)
                            report['preserved_fields'] += 1
                            if not explicitly_empty and ((needs_arabic(arabic) and not source_verified(english, arabic)) or identifier_repair):
                                report['unmatched'].append({'page_id': page.pk, 'slug': page.slug,
                                    'object_type': object_type, 'object_id': pk, 'field': entry['field'],
                                    'path': entry['path'], 'english': english, 'existing_arabic': arabic,
                                    'reason': ('Saved translation changes a tournament bracket identifier; use --repair-incomplete to restore it'
                                               if identifier_repair else 'Existing translation contains Latin text; preserved for review')})
                            continue
                        if not english.strip() or (not needs_arabic(english) and not (repair and identifier_repair)): continue
                        identity = {'page_id': page.pk, 'slug': page.slug, 'object_type': object_type,
                                    'object_id': pk, 'field': entry['field'], 'path': entry['path'], 'english': english}
                        if repair: identity['existing_arabic'] = arabic
                        target, direct = (source_target, True) if restore_source else ((english, True) if identifier_repair else resolve_text(english))
                        if not identifier_repair and (target == english or not target or not re.search('[\u0600-\u06ff]', target)):
                            report['unmatched'].append(identity)
                            continue
                        qa = check_pair(english, target)
                        if qa['errors']:
                            report['rejected'].append({**identity, 'candidate_arabic': target, 'errors': qa['errors']})
                            continue
                        # Do not store a partial generated fallback as a completed translation.
                        if needs_arabic(target) and not source_verified(english, target):
                            report['unmatched'].append(identity)
                            continue
                        if export_path: export_candidates[english].add(target)
                        data[f'ar_{index}'] = target
                        matched += 1
                    if not matched: continue
                    form = BilingualForm(data, entries=entries, revision=rev)
                    if not form.is_valid():
                        report['conflicts'].append({'page_id': page.pk, 'object': list(key), 'error': form.errors.get_json_data()})
                        continue
                    report['matched_fields'] += matched
                    page_summary['matched'] += matched
                    page_forms.append((key, form))
                if options['apply'] and page_forms:
                    try:
                        page_summary['applied'] = save_arabic_seed_page(page.pk, actor, rev, page_forms, repair_incomplete=options['repair_incomplete'], source_pairs=source_normalized if options['overwrite_source'] else None)
                        report['applied_fields'] += page_summary['applied']
                    except EditorialError as exc:
                        report['conflicts'].append({'page_id': page.pk, 'error': str(exc)})
                page_summary['missing'] = len(report['unmatched']) + len(report['rejected']) + len(report['conflicts']) - missing_before
                report['page_coverage'].append(page_summary)
                if report['pages'] % 25 == 0:
                    self.stdout.write(f"Processed {report['pages']} pages; matched {report['matched_fields']} fields; elapsed {perf_counter() - started:.1f}s.")
                    self.stdout.flush()
            if report['shared']['included']:
                report['phase'] = 'shared_translations'
                report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                self.stdout.write('Starting shared translation validation.')
                self.stdout.flush()
                shared = {}
                name_candidates = defaultdict(set)
                shared_pairs = supplied if options['include_supplied_shared'] else (storefront_pairs if options['storefront_source'] else pairs)
                for shared_index, (english, arabic) in enumerate(shared_pairs.items(), 1):
                    if shared_index % 1000 == 0:
                        self.stdout.write(f'Validated {shared_index}/{len(shared_pairs)} shared source pairs.')
                        self.stdout.flush()
                    if not re.search('[\u0600-\u06ff]', arabic): continue
                    qa = check_pair(english, arabic)
                    if needs_arabic(arabic) and not source_verified(english, arabic):
                        qa = {**qa, 'errors': [*qa['errors'], 'Arabic still contains untranslated Latin prose.']}
                    if qa['errors']:
                        report['shared']['rejected'].append({'english': english, 'errors': qa['errors']})
                        continue
                    shared[('cms.display_text', hashlib.sha256(english.encode()).hexdigest())] = arabic
                    if len(english) <= 200 and '<' not in english and '\n' not in english:
                        from cms.i18n import catalog_name_slugs
                        for slug in catalog_name_slugs(english): name_candidates[slug].add(arabic)
                shared.update({('catalog.name', slug): next(iter(values)) for slug, values in name_candidates.items() if len(values) == 1})
                if options['storefront_source']:
                    from cms.bilingual import literal_arabic_pairs
                    shared.update(literal_arabic_pairs(shared_pairs.values()))
                report['shared']['matched'] = len(shared)
                if options['apply']:
                    self.stdout.write(f"Saving {len(shared)} shared translations; existing complete values are preserved.")
                    self.stdout.flush()
                    def shared_progress(done, total):
                        if done % 5000 == 0 or done == total:
                            self.stdout.write(f'Checked/saved {done}/{total} shared translations.')
                            self.stdout.flush()
                    report['shared']['applied'] = save_arabic_seed_shared(actor, shared.items(), repair_incomplete=options['repair_incomplete'], overwrite_verified=bool(options['overwrite_source'] and not options['include_supplied_shared']), progress=shared_progress)
                self.stdout.write('Shared translations complete.')
                self.stdout.flush()
            if options['storefront_source'] and not selected:
                from cms.blog_translations import import_blog_source_pairs
                report['blogs'] = import_blog_source_pairs(storefront_pairs, actor, apply=options['apply'], overwrite=options['overwrite_source'])
            if options['publish']:
                report['phase'] = 'publication'
                report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                from cms.editorial import fingerprint
                from cms.locale_release import arabic_editorial_candidate, publish_arabic_release
                from cms.models import PageLocaleRelease
                from cms.public_cache import batch_public_cache_invalidation
                report['publication'] = []
                self.stdout.write(f"Starting publication checks for {len(report['page_coverage'])} pages.")
                self.stdout.flush()
                with batch_public_cache_invalidation():
                    for publication_index, page_summary in enumerate(report['page_coverage'], 1):
                        self.stdout.write(f"Publication {publication_index}/{len(report['page_coverage'])}: {page_summary['slug']}; elapsed {perf_counter() - started:.1f}s.")
                        self.stdout.flush()
                        page = SitePage.objects.get(pk=page_summary['page_id'])
                        row = {'page_id': page.pk, 'slug': page.slug}
                        report['publication'].append(row)
                        if not page.is_published:
                            row['status'] = 'unpublished_page'
                            continue
                        # A native article replaces those source sections on publish.
                        # Field rows left unmatched inside them must not keep the old English release.
                        has_article = any(item.get('page_id') == page.pk for item in report['source_articles'])
                        if page_summary['missing'] and not has_article:
                            row['status'] = 'translation_gaps'
                            continue
                        release = PageLocaleRelease.objects.filter(page=page, locale='ar', status='published').first()
                        if (release and release.source_revision == fingerprint(page_rows(page))
                                and release.payload.get('_approved_fields') == arabic_editorial_candidate(page)):
                            from cms.locale_release import coverage_issues
                            from cms.services import serialize_page
                            from cms.http import localize_response_display
                            issues = coverage_issues(localize_response_display(serialize_page(page, locale='ar', review_locale=True), 'ar'))
                            if issues:
                                row.update(status='translation_gaps', issues=issues)
                                report['conflicts'].append({'page_id': page.pk, 'slug': page.slug,
                                    'error': 'Public Arabic payload still contains English.', 'issues': issues})
                                continue
                            if not coverage_issues(release.payload):
                                row['status'] = 'unchanged'
                                continue
                            # Refresh snapshots created before new display fields
                            # were audited, even when editorial copy is unchanged.
                        try:
                            publish_arabic_release(page.pk, actor)
                        except EditorialError as exc:
                            row.update(status='translation_gaps', error=str(exc), issues=getattr(exc, 'issues', []))
                            report['conflicts'].append({'page_id': page.pk, 'slug': page.slug, 'error': str(exc), 'issues': getattr(exc, 'issues', [])})
                        else:
                            row['status'] = 'published'
            report['status'] = 'complete'
            published_ids = {row['page_id'] for row in report.get('publication') or [] if row.get('status') == 'published'}
            blocking_unmatched = [row for row in report['unmatched'] if row.get('page_id') not in published_ids]
            report['coverage_complete'] = not any((
                blocking_unmatched, report['rejected'], report['conflicts'], report['shared']['rejected'],
                report.get('blogs', {}).get('missing'), report.get('blogs', {}).get('rejected'),
            ))
        finally:
            report.setdefault('status', 'interrupted')
            report['cache_invalidation'] = 'not_requested'
            if options['apply']:
                if options['skip_cache_invalidation']:
                    report['cache_invalidation'] = 'skipped'
                elif (report['applied_fields'] or report['shared']['applied'] or report.get('publication')
                      or any(row['applied'] for row in report['source_articles']) or report['status'] == 'complete'):
                    # Writes have committed. Keep their count/report even if shared cache is down.
                    # Also retry invalidation on a resumed run with no remaining fields to write.
                    try:
                        bump_public_cache()
                    except Exception as exc:
                        report['cache_invalidation'] = 'failed'
                        report['cache_error_type'] = type(exc).__name__
                    else:
                        report['cache_invalidation'] = 'complete'
            report['unmatched_unique_sources'] = len({row['english'] for row in report['unmatched']})
            report['rejected_unique_sources'] = len({row['english'] for row in report['rejected']})
            kinds = {row['page_id']: row['entity_kind'] or row['page_type'] for row in report['page_coverage']}
            report['unmatched_by_page_type'] = dict(Counter(kinds.get(row['page_id'], 'unknown') for row in report['unmatched']))
            report['elapsed_seconds'] = round(perf_counter() - started, 3)
            if export_path:
                exported = {english: next(iter(values)) for english, values in export_candidates.items()
                            if len(values) == 1 and not needs_arabic(next(iter(values))) and not check_pair(english, next(iter(values)))['errors']}
                report['exported_pairs'] = len(exported)
                report['ambiguous_export_sources'] = sorted(english for english, values in export_candidates.items() if len(values) > 1)
                try:
                    from tempfile import NamedTemporaryFile
                    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=export_path.parent, delete=False) as stream:
                        temp_export = Path(stream.name)
                        stream.write(json.dumps(exported, ensure_ascii=False, indent=2) + '\n')
                    temp_export.replace(export_path)
                except OSError as exc:
                    if 'temp_export' in locals(): temp_export.unlink(missing_ok=True)
                    report['export_error'] = str(exc)
            report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        summary = {k: len(v) if isinstance(v, list) else v for k, v in report.items()}
        if 'blogs' in report:
            summary['blogs'] = {key: len(value) if isinstance(value, list) else value for key, value in report['blogs'].items()}
        summary['shared'] = {**report['shared'], 'rejected': len(report['shared']['rejected'])}
        self.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2))
        self.stdout.write('See --report for publication results and remaining text. Existing approved releases are preserved when validation fails.')

        if report.get('export_error'):
            raise CommandError('Translations were processed, but the export could not be written. See --report and rerun with a writable export path.')
        if report['cache_invalidation'] == 'skipped':
            self.stdout.write(self.style.WARNING('Cache refresh skipped. Refresh the shared CMS cache from the application server before checking live API responses.'))
        if report['cache_invalidation'] == 'failed':
            raise CommandError('Translations were saved, but CMS cache refresh failed. See the report. Restore cache connectivity and rerun, or refresh the cache from the application server.')
        if report['conflicts']:
            for conflict in report['conflicts']:
                self.stderr.write(json.dumps(conflict, ensure_ascii=False))
            raise CommandError('Some content could not be saved. See the report; resolve conflicts and rerun safely.')

        if options['fail_on_missing'] and not report['coverage_complete']:
            raise CommandError('Arabic coverage is incomplete. Translate the unmatched source strings in the report and rerun with --translations.')
