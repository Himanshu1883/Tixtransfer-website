"""Offline bilingual blog migration using the existing article importer and LocaleString editor."""
import gzip
import json
from pathlib import Path
from urllib.parse import urlsplit
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from api.models import User
from cms.models import BlogPost, LocaleString
from cms.blog_article_scraper import upsert_blog_article, preserve_blog_faq_headings
from cms.blog_translations import FIELDS, OBJECT_TYPE
from cms.locale_import import upsert_locale_fields
from cms.editorial import authorise
from cms.write_audit import audit_actor
from cms.public_cache import batch_public_cache_invalidation, bump_public_cache


class Command(BaseCommand):
    help = 'Report/import bundled English and source Arabic blog articles. No network or image uploads.'

    def add_arguments(self, parser):
        parser.add_argument('--source', default=str(Path(__file__).resolve().parents[2] / 'seed_data/blog_launch_source.json.gz'))
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--authors-only', action='store_true', help='Fill missing authors on existing posts without changing article content.')
        parser.add_argument('--overwrite-source', action='store_true')
        parser.add_argument('--repair-incomplete-arabic', action='store_true', help='Repair source-backed Arabic fields containing English; preserve English articles, complete Arabic and intentional blanks.')
        parser.add_argument('--actor-email')
        parser.add_argument('--report')
        parser.add_argument('--slug', help='Import only this bundled article.')

    def handle(self, *args, **options):
        with gzip.open(options['source'], 'rt', encoding='utf-8') as stream:
            bundle = json.load(stream)
        if options['slug']:
            bundle['posts'] = [row for row in bundle['posts'] if row['slug'] == options['slug']]
            if not bundle['posts']:
                raise CommandError('Article is not present in the source bundle.')
        actor = None
        if options['apply']:
            if not options['actor_email']:
                raise CommandError('--apply requires --actor-email for audit attribution.')
            actor = authorise(User.objects.get(email__iexact=options['actor_email']))
        result = {'source_posts':len(bundle['posts']), 'arabic_posts':0, 'applied':0,
                  'created_posts':0, 'updated_posts':0, 'unchanged_posts':0,
                  'preserved':[], 'gaps':bundle.get('gaps',[])}
        with batch_public_cache_invalidation() as publication:
            for index, row in enumerate(bundle['posts'], 1):
                if index == 1 or index % 20 == 0 or index == len(bundle['posts']):
                    self.stdout.write(f'Checking blog {index}/{len(bundle["posts"])}: {row["slug"]}')
                    self.stdout.flush()
                for lang in ('en','ar'):
                    if lang not in row:
                        continue
                    evidence = row.get('sources',{}).get(lang,{})
                    url = urlsplit(evidence.get('url',''))
                    if url.scheme != 'https' or url.netloc != 'www.1boxoffice.com' or url.path != f'/{lang}/blog/{row["slug"]}' or len(evidence.get('sha256','')) != 64:
                        raise CommandError('Invalid source evidence: '+row['slug'])
                    row[lang]['content_html'] = preserve_blog_faq_headings(row[lang]['content_html'])
                if 'ar' in row:
                    result['arabic_posts'] += 1
                existing = BlogPost.objects.filter(slug=row['slug']).first()
                if options['authors_only']:
                    if not existing:
                        result['gaps'].append({'slug': row['slug'], 'reason': 'article_missing'})
                        continue
                    name = str(row['en'].get('author_name') or '').strip()
                    if not name:
                        result['gaps'].append({'slug': row['slug'], 'reason': 'source_author_missing'})
                        continue
                    if existing.author_name and existing.author_name != name:
                        result['preserved'].append(row['slug'])
                        continue
                    updates = {}
                    if not existing.author_name:
                        updates['author_name'] = name[:128]
                    if not existing.author_bio and row['en'].get('author_bio'):
                        updates['author_bio'] = row['en']['author_bio']
                    if options['apply']:
                        with transaction.atomic(), audit_actor(actor, 'blog-source-authors'):
                            if updates:
                                for key, value in updates.items():
                                    setattr(existing, key, value)
                                existing.save(update_fields=list(updates))
                                result['applied'] += 1
                            saved = set(LocaleString.objects.filter(object_type=OBJECT_TYPE,
                                object_id=str(existing.pk), locale='ar').values_list('field_name', flat=True))
                            values = {key: row.get('ar', {}).get(key) for key in ('author_name', 'author_bio')
                                      if key not in saved and row.get('ar', {}).get(key)}
                            if values:
                                upsert_locale_fields(OBJECT_TYPE, existing.pk, 'ar', values)
                    continue
                preserve_english = existing and existing.content_html and existing.content_html != row['en']['content_html'] and not options['overwrite_source']
                if preserve_english:
                    result['preserved'].append(row['slug'])
                    if not options['repair_incomplete_arabic']:
                        continue
                if not options['apply']:
                    continue
                with transaction.atomic(), audit_actor(actor, 'blog-launch-source'):
                    published = existing.is_published if existing else True
                    post, status = (existing, 'skipped') if preserve_english else upsert_blog_article(row['en'], force=options['overwrite_source'], skip_images=True)
                    result[{'created':'created_posts', 'updated':'updated_posts', 'skipped':'unchanged_posts'}[status]] += 1
                    if post.is_published != published:
                        post.is_published = published
                        post.save(update_fields=['is_published','updated_at'])
                    result['applied'] += status != 'skipped'
                    if 'ar' in row:
                        # Categories are classified on the English archive; the Arabic
                        # article source has only its topic chip, not that CMS label.
                        from cms.blog_translations import ARABIC_CATEGORIES
                        if not row['ar'].get('category_label') and post.category_label in ARABIC_CATEGORIES:
                            row['ar']['category_label'] = ARABIC_CATEGORIES[post.category_label]
                        saved = dict(LocaleString.objects.filter(object_type=OBJECT_TYPE,object_id=str(post.pk),locale='ar').values_list('field_name','value'))
                        from cms.blog_translations import blog_field_needs_arabic
                        values={key:row['ar'][key] for key in FIELDS if row['ar'].get(key) and (key not in saved or (options['overwrite_source'] and saved[key].strip()) or
                            (options['repair_incomplete_arabic'] and saved.get(key, '').strip() and blog_field_needs_arabic(saved[key])))}
                        values={key:value for key,value in values.items() if saved.get(key)!=value}
                        if values:
                            upsert_locale_fields(OBJECT_TYPE,post.pk,'ar',values)
                            from cms.bilingual import literal_arabic_pairs, save_arabic_seed_shared
                            save_arabic_seed_shared(actor,literal_arabic_pairs(values.values()))
                            result['applied'] += len(values)
            if options['apply']:
                bump_public_cache()
        result['cache_published'] = not publication.get('publication_failed', False) if options['apply'] else None
        if options['report']:
            Path(options['report']).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        self.stdout.write(json.dumps({key:value if not isinstance(value,list) else len(value) for key,value in result.items()},ensure_ascii=False))
        if result['cache_published'] is False:
            raise CommandError('Blog content was saved, but cache publication failed. Restore the cache connection and rerun this command.')
