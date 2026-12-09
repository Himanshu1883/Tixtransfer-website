from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from cms.blog_archive_scraper import (
    import_blog_archive,
    scrape_blog_archive_cards,
    scrape_blog_hero_image,
)
from cms.blog_article_scraper import import_blog_articles, listing_article_slugs


class Command(BaseCommand):
    help = (
        'Scrape every public 1boxoffice.com /en/blog listing page (currently ~25 pages), '
        'upload card images to S3, and upsert cms_blog_posts for the paginated /api/cms/blog/posts/ grid.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Print scraped cards without writing the database or S3.',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Re-upload images even when a CMS S3 asset already exists.',
        )
        parser.add_argument(
            '--skip-images',
            action='store_true',
            help='Keep remote image URLs (no S3 upload).',
        )
        parser.add_argument(
            '--max-pages',
            type=int,
            default=40,
            help='Stop after this many listing pages (default 40).',
        )
        parser.add_argument(
            '--skip-hero',
            action='store_true',
            help='Do not scrape or apply the /blog hero background image.',
        )
        parser.add_argument(
            '--hero-only',
            action='store_true',
            help='Only scrape/upload the blog hero image (skip the article archive).',
        )
        parser.add_argument(
            '--articles',
            type=int,
            nargs='?',
            const=5,
            default=0,
            metavar='N',
            help='Also scrape the latest N article bodies (default 5 when the flag is passed with no number).',
        )

    def handle(self, *args, **options):
        dry_run = bool(options['dry_run'])
        force = bool(options['force'])
        skip_images = bool(options['skip_images'])
        skip_hero = bool(options['skip_hero'])
        hero_only = bool(options['hero_only'])
        max_pages = int(options['max_pages'] or 40)

        if not skip_hero:
            if dry_run:
                self.stdout.write('Would scrape blog hero image to S3 and set CMS background_image_url.')
            else:
                self.stdout.write(self.style.NOTICE('Scraping blog hero image…'))
                hero_url = scrape_blog_hero_image(force=force)
                if hero_url:
                    self.stdout.write(self.style.SUCCESS(f'Hero -> {hero_url[:90]}'))
                else:
                    self.stdout.write(self.style.WARNING('Blog hero image failed.'))

        if hero_only:
            return

        self.stdout.write(self.style.NOTICE(f'Scraping 1boxoffice.com/en/blog (max {max_pages} pages)…'))
        try:
            cards = scrape_blog_archive_cards(max_pages=max_pages)
        except Exception as exc:
            raise CommandError(str(exc)) from exc

        if not cards:
            self.stdout.write(self.style.WARNING('No blog cards found.'))
            return

        featured = sum(1 for row in cards if row.get('is_featured'))
        self.stdout.write(f'Found {len(cards)} posts ({featured} featured).')
        if dry_run:
            for row in cards[:12]:
                self.stdout.write(f"  {row['slug']} · {row.get('published_at')} · {row['title'][:70]}")
            if len(cards) > 12:
                self.stdout.write(f'  … {len(cards) - 12} more')
            return

        stats = import_blog_archive(cards, force=force, skip_images=skip_images)
        self.stdout.write(
            self.style.SUCCESS(
                f"Blog archive imported. created={stats['created']} updated={stats['updated']} total={stats['total']}"
            )
        )

        article_limit = int(options.get('articles') or 0)
        if article_limit <= 0:
            return
        slugs = listing_article_slugs(limit=article_limit)
        if not slugs:
            self.stdout.write(self.style.WARNING('No article slugs to scrape.'))
            return
        self.stdout.write(self.style.NOTICE(f'Scraping {len(slugs)} article page(s)…'))
        article_stats = import_blog_articles(
            slugs,
            force=force,
            skip_images=skip_images,
            dry_run=False,
        )
        for row in article_stats.get('rows') or []:
            images = (row.get('content_html') or '').count('<img')
            self.stdout.write(
                f"  {row['slug']} · author={row.get('author_name') or '-'} · "
                f"imgs={images} · html={len(row.get('content_html') or '')} chars"
            )
        for error in article_stats.get('errors') or []:
            self.stdout.write(self.style.WARNING(f'  {error}'))
        self.stdout.write(
            self.style.SUCCESS(
                f"Blog articles imported. created={article_stats['created']} "
                f"updated={article_stats['updated']} skipped={article_stats['skipped']} "
                f"errors={len(article_stats['errors'])}"
            )
        )
