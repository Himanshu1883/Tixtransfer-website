"""Import reviewed source translations by exact English copy, never by foreign DB IDs."""
from html import unescape
import unicodedata
import gzip
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from cms.models import LocaleString, SitePage, PageSection, SectionItem, NavItem, NavMenu

SOURCE = Path(__file__).resolve().parents[2] / 'locale_data/ar/legacy'
KEYS = {'authors_lang':'author_id','banners_lang':'banner_id','blog_category_lang':'blog_category_id',
        'blog_lang':'blog_id','blog_tags_lang':'blog_tag_id','event_popup_message_lang':'event_popup_msg_id',
        'game_category_lang':'game_cat_id','group_events_lang':'group_event_id','leagues_cups_lang':'leagues_cups_id',
        'match_info_lang':'match_id','menu_setting_list_lang':'menu_setting_id','otherevent_category_lang':'other_event_cat_id',
        'promotion_banner_lang':'promotion_id','seo_venue_list_lang':'venue_id','seo_city_list_lang':'country_id','seo_country_list_lang':'country_id','seller_notes_restriction_lang':'seller_notes_id','split_types_lang':'split_type_id',
        'stadium_seats_lang':'stadium_seat_id','static_page_lang':'static_page_id','teams_lang':'team_id',
        'ticket_details_lang':'ticket_details_id','ticket_types_lang':'ticket_type_id','tournament_group_lang':'tournament_group_id',
        'tournament_lang':'tournament_id'}

def translation_pairs(directory):
    candidates = defaultdict(set)
    report = {'unmapped_tables': [], 'unpaired_rows': 0}
    manifest = json.loads((directory / 'manifest.json').read_text())
    for table, meta in manifest.items():
        raw = gzip.decompress((directory / meta['file']).read_bytes())
        if hashlib.sha256(raw).hexdigest() != meta['sha256']:
            raise CommandError(f'Checksum mismatch: {table}')
        rows = json.loads(raw)
        key = KEYS.get(table)
        if key not in meta['columns']:
            report['unmapped_tables'].append(table); continue
        pairs = defaultdict(lambda: defaultdict(list))
        for row in rows:
            pairs[(row[key], row.get('store_id'))][row['language']].append(row)
        for languages in pairs.values():
            if len(languages['en']) != 1 or len(languages['ar']) != 1:
                report['unpaired_rows'] += 1; continue
            en, ar = languages['en'][0], languages['ar'][0]
            for field, value in en.items():
                # Only public prose/name fields; never slugs, links, identifiers or assets.
                if field in ('language','id','name'):
                    allowed = field == 'name'
                else:
                    allowed = bool(re.search(r'(title|description|descrption|content|heading|h[12]_tag|_name|_label|faq)$', field) or re.search(r'content_(?:[1-4]|top|left|right)$',field))
                translated = ar.get(field)
                if allowed and isinstance(value,str) and value.strip() and isinstance(translated,str) and re.search('[\u0600-\u06ff]',translated):
                    candidates[value.strip()].add(translated.strip())
    report['ambiguous_strings'] = sum(len(v)>1 for v in candidates.values())
    return {k:next(iter(v)) for k,v in candidates.items() if len(v)==1}, report

def normalize_copy(value):
    """Match encoding/spacing differences only; never fuzzy-match different prose."""
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', unescape(value))).strip()


def normalized_pairs(pairs):
    candidates = defaultdict(set)
    for english, arabic in pairs.items():
        candidates[normalize_copy(english)].add(arabic)
    return {key: next(iter(values)) for key, values in candidates.items() if len(values) == 1}


class Command(BaseCommand):
    help = 'Dry-run exact-match Arabic import from exported public content; --apply writes missing translations only.'
    def add_arguments(self, parser):
        parser.add_argument('--apply',action='store_true')
        parser.add_argument('--skip-cache-invalidation', action='store_true', help='Invalidate CMS cache separately on the application server.')
        parser.add_argument('--source',type=Path,default=SOURCE)
    def handle(self,*args,**options):
        if not (options['source'] / 'manifest.json').is_file():
            raise CommandError('Translation export not found. Pass --source /path/to/legacy containing manifest.json.')
        pairs,report=translation_pairs(options['source'])
        normalized = normalized_pairs(pairs)
        fields={'label','title','heading','subheading','body','description','cta_label','subtitle','badge','seo_title','seo_description'}
        existing=set(LocaleString.objects.filter(locale='ar').exclude(value='').values_list('object_type','object_id','field_name'))
        pending=[]; unmatched=0
        for model,kind in [(SitePage,'cms.site_page'),(PageSection,'cms.page_section'),(SectionItem,'cms.section_item'),(NavItem,'cms.nav_item'),(NavMenu,'cms.nav_menu')]:
            names=fields & {f.name for f in model._meta.fields}
            for row in model.objects.only('pk',*names).iterator(chunk_size=500):
                for field in names:
                    value=getattr(row,field,'')
                    if not value or (kind,str(row.pk),field) in existing: continue
                    target=pairs.get(value.strip()) or normalized.get(normalize_copy(value))
                    if target: pending.append((kind,str(row.pk),field,target))
                    elif re.search('[A-Za-z]',value): unmatched+=1
        # Shared display-name lookup supports generated catalogue menu/event labels.
        from cms.translation import catalog_name_slugs
        names = defaultdict(set)
        for english, arabic in pairs.items():
            if len(english) <= 200 and '<' not in english and '\n' not in english:
                for slug in catalog_name_slugs(english):
                    if slug: names[slug].add(arabic)
        for slug, values in names.items():
            key = ('catalog.name', slug, 'label')
            if len(values) == 1 and key not in existing:
                pending.append((*key, next(iter(values))))
        report.update(unique_source_pairs=len(pairs),matched_fields=len(pending),unmatched_fields=unmatched,applied=0)
        if options['apply']:
            # Keep transactions bounded so interrupted imports resume without an hour-long rollback.
            for start in range(0, len(pending), 250):
                with transaction.atomic():
                    for kind,pk,field,value in pending[start:start + 250]:
                        row,created=LocaleString.objects.get_or_create(object_type=kind,object_id=pk,field_name=field,locale='ar',defaults={'value':value})
                        if created:
                            report['applied'] += 1
                        elif not row.value:
                            row.value=value;row.save(update_fields=['value'])
                            report['applied'] += 1
                self.stdout.write(f"Processed {min(start + 250, len(pending))}/{len(pending)}")
                self.stdout.flush()
            if report['applied'] and not options['skip_cache_invalidation']:
                from cms.cache_invalidation import invalidate_public_cms_cache
                invalidate_public_cms_cache()
        self.stdout.write(json.dumps(report,ensure_ascii=False,indent=2))
