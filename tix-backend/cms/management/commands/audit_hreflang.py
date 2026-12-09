"""Audit language pairs; optionally publish complete existing Arabic translations."""
import json
from time import monotonic
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from api.models import User
from cms.models import SitePage, BlogPost
from cms.seo_routes import PUBLIC_TYPES, page_path, is_private_path
from cms.seo import page_config
from cms.internal_links import published_alternates
from cms.locale_release import coverage_issues, publish_arabic_release
from cms.editorial import authorise, EditorialError
from cms.public_cache import batch_public_cache_invalidation


class Command(BaseCommand):
    help = 'Report hreflang gaps; --apply publishes only complete existing Arabic copy, never translates text.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--actor-email')
        parser.add_argument('--slug', action='append')
        parser.add_argument('--report', required=True)

    def handle(self, *args, **options):
        actor = None
        if options['apply']:
            if not options['actor_email']:
                raise CommandError('--apply requires --actor-email for the publication audit.')
            actor = User.objects.filter(email__iexact=options['actor_email']).first()
            if not actor:
                raise CommandError('Admin user not found.')
            authorise(actor)
        pages = SitePage.objects.filter(page_type__in=PUBLIC_TYPES, is_published=True).order_by('slug')
        if options['slug']:
            pages = pages.filter(slug__in=options['slug'])
        rows = []
        started = monotonic()
        total = pages.count()
        self.stderr.write(f"Auditing {total} pages; existing published pairs are skipped.")
        self.stderr.flush()
        from cms.services import serialize_page
        with batch_public_cache_invalidation():
            for number, page in enumerate(pages.iterator(chunk_size=100), 1):
                self.stderr.write(f"[{number}/{total}] {page.slug} ({monotonic() - started:.1f}s)")
                self.stderr.flush()
                path = page_path(page)
                if not path or is_private_path(path):
                    continue
                config = page_config(page)
                row = {'slug': page.slug, 'path': path, 'status': 'excluded', 'issues': []}
                # Even complete Arabic cannot make an alias/noindex URL an eligible pair.
                eligible = published_alternates(page, config, approved=True, path=path)
                if eligible:
                    if published_alternates(page, config, path=path):
                        row['status'] = 'paired'
                    else:
                        if options['apply']:
                            # Publication validates under its lock. Do not render the
                            # same live catalogue once here and again in publication.
                            try:
                                publish_arabic_release(page.pk, actor)
                                row['status'] = 'published'
                            except EditorialError as error:
                                row.update(status='translation_gaps', issues=[{'reason': str(error)}])
                        else:
                            issues = coverage_issues(serialize_page(page, locale='ar', review_locale=True))
                            row.update(status='translation_gaps' if issues else 'ready_for_release', issues=issues)
                else:
                    row['issues'] = [{'reason': 'Noindex, noncanonical, private, buy, or redirected URL; not a hreflang candidate.'}]
                rows.append(row)
                self.stderr.write(f"  {row['status']}")
                self.stderr.flush()
        from cms.blog_translations import blog_alternates, blog_arabic_issues
        posts = BlogPost.objects.filter(is_published=True).order_by('slug')
        if options['slug']:
            posts = posts.filter(slug__in=options['slug'])
        for post in posts:
            issues = blog_arabic_issues(post)
            rows.append({'slug': post.slug, 'path': '/blog/' + post.slug,
                'status': 'paired' if blog_alternates(post) else 'translation_gaps' if issues else 'excluded',
                'issues': [{'field': field, 'reason': 'Missing Arabic or English fallback'} for field in issues]})
        summary = {state: sum(row['status'] == state for row in rows) for state in sorted({row['status'] for row in rows})}
        Path(options['report']).write_text(json.dumps({'summary': summary, 'pages': rows}, ensure_ascii=False, indent=2), encoding='utf-8')
        self.stdout.write(json.dumps(summary))
        self.stderr.write(f"Finished in {monotonic() - started:.1f}s. Report: {options['report']}")
