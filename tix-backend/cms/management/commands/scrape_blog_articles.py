from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from cms.blog_article_scraper import import_blog_articles, listing_article_slugs


class Command(BaseCommand):
    help = (
        'Scrape public 1boxoffice.com /en/blog/<slug> article pages, upload inline images to S3, '
        'and store sanitized body HTML on cms_blog_posts for GET /api/cms/blog/posts/<slug>/.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--limit',
            type=int,
            default=5,
            help='How many latest listing posts to scrape (default 5). Ignored when --slug is set.',
        )
        parser.add_argument(
            '--slug',
            action='append',
            default=[],
            help='Scrape this slug only (repeatable).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Parse and print titles without writing the database or S3.',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Overwrite existing article bodies and re-upload images.',
        )
        parser.add_argument(
            '--skip-images',
            action='store_true',
            help='Keep remote image URLs (no S3 upload).',
        )

    def handle(self, *args, **options):
        slugs = [item.strip() for item in (options.get('slug') or []) if item and item.strip()]
        if not slugs:
            slugs = listing_article_slugs(limit=int(options.get('limit') or 5))
        if not slugs:
            raise CommandError('No blog slugs to scrape. Import the archive first or pass --slug.')

        self.stdout.write(self.style.NOTICE(f'Scraping {len(slugs)} article page(s)…'))
        try:
            stats = import_blog_articles(
                slugs,
                force=bool(options.get('force')),
                skip_images=bool(options.get('skip_images')),
                dry_run=bool(options.get('dry_run')),
            )
        except Exception as exc:
            raise CommandError(str(exc)) from exc

        for row in stats.get('rows') or []:
            images = (row.get('content_html') or '').count('<img')
            self.stdout.write(
                f"  {row['slug']} · author={row.get('author_name') or '-'} · "
                f"imgs={images} · html={len(row.get('content_html') or '')} chars"
            )
        for error in stats.get('errors') or []:
            self.stdout.write(self.style.WARNING(f'  {error}'))
        if options.get('dry_run'):
            self.stdout.write(self.style.SUCCESS(f"Dry run parsed={stats['parsed']}"))
            return
        self.stdout.write(
            self.style.SUCCESS(
                f"Blog articles imported. created={stats['created']} updated={stats['updated']} "
                f"skipped={stats['skipped']} errors={len(stats['errors'])}"
            )
        )
