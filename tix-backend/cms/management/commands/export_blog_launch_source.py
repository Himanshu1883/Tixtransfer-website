"""Build the offline blog seed from the source's published blog sitemaps."""
import gzip
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup
from django.core.management.base import BaseCommand, CommandError

from cms.blog_article_scraper import parse_blog_article_html, _DROP_SELECTORS


ORIGIN = 'https://www.1boxoffice.com'


def read_source(url):
    for attempt in range(3):
        try:
            response = requests.get(url, timeout=(10, 45))
            response.raise_for_status()
            break
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(attempt + 1)
    # Requests percent-encodes Unicode slugs (e.g. Mjällby); this is not a redirect.
    requested_url = requests.Request('GET', url).prepare().url
    if response.url.rstrip('/') != requested_url.rstrip('/'):
        raise ValueError(f'Source redirected to {response.url}')
    return response


def article_snapshot(locale, slug):
    url = f'{ORIGIN}/{locale}/blog/{slug}'
    response = read_source(url)
    soup = BeautifulSoup(response.text, 'html.parser')
    article = soup.select_one('article.blog-article-body') or soup.select_one('article')
    if article is None:
        raise ValueError('No article body on source page')
    for selector in _DROP_SELECTORS:
        for node in article.select(selector):
            node.decompose()
    blocks = article.select('.blog-article-content') or [article]
    source_words = sum(len(block.get_text(' ', strip=True).split()) for block in blocks)
    row = parse_blog_article_html(response.text, slug)
    topic = soup.select_one('.blog-article-chip')
    if topic:
        row['topic_label'] = topic.get_text(' ', strip=True)
        if locale == 'en':
            from cms.blog_archive_scraper import _classify
            row['category_slug'], row['category_label'], _ = _classify(row['topic_label'], '', row['title'])
    parsed = BeautifulSoup(row['content_html'], 'html.parser')
    words = len(parsed.get_text(' ', strip=True).split())
    if not row['title'] or not words or words < source_words * .9:
        raise ValueError(f'Incomplete article: extracted {words}/{source_words} words')
    if row['published_at']:
        row['published_at'] = row['published_at'].isoformat()
    return row, {'url': url, 'sha256': hashlib.sha256(response.content).hexdigest()}, {
        'locale': locale, 'slug': slug, 'source_words': source_words, 'words': words,
        'headings': len(parsed.select('h2,h3,h4,h5,h6')), 'tables': len(parsed.select('table')),
        'images': len(parsed.select('img')), 'author': row['author_name'],
        'source_short': source_words < 80,
    }


class Command(BaseCommand):
    help = 'Refresh the complete English/Arabic offline blog seed; no database or uploads.'

    def add_arguments(self, parser):
        parser.add_argument('--output', default=str(Path(__file__).resolve().parents[2] / 'seed_data/blog_launch_source.json.gz'))
        parser.add_argument('--report', required=True)
        parser.add_argument('--workers', type=int, default=4)
        parser.add_argument('--snapshot-dir', help='Save successful snapshots and resume interrupted scrapes from this directory.')
        parser.add_argument('--normalize-arabic', action='store_true', help='Apply reviewed Arabic display terms while preserving links and source checksums.')

    def handle(self, *args, **options):
        jobs = set()
        for locale in ('en', 'ar'):
            response = read_source(f'{ORIGIN}/sitemap/{locale}/blogs.xml')
            for node in ElementTree.fromstring(response.content).iter():
                if node.tag.rsplit('}', 1)[-1] != 'loc':
                    continue
                url = urlsplit(node.text or '')
                prefix = f'/{locale}/blog/'
                slug = url.path.removeprefix(prefix).strip('/')
                if url.netloc == 'www.1boxoffice.com' and url.path.startswith(prefix) and slug and '/' not in slug and slug != 'rss':
                    jobs.add((locale, slug))
        if not jobs:
            raise CommandError('Source sitemaps contain no articles')
        report = {'discovered': len(jobs), 'articles': [], 'gaps': []}
        posts = {}
        snapshot_dir = Path(options['snapshot_dir']) if options['snapshot_dir'] else None
        if snapshot_dir:
            snapshot_dir.mkdir(parents=True, exist_ok=True)
        def snapshot(job):
            path = snapshot_dir / f'{job[0]}--{job[1]}.json' if snapshot_dir else None
            if path and path.exists():
                return json.loads(path.read_text())
            result = article_snapshot(*job)
            if path:
                path.write_text(json.dumps(result, ensure_ascii=False))
            return result
        with ThreadPoolExecutor(max_workers=max(1, min(options['workers'], 4))) as pool:
            futures = {pool.submit(snapshot, job): job for job in sorted(jobs)}
            for index, future in enumerate(as_completed(futures), 1):
                locale, slug = futures[future]
                try:
                    row, evidence, stats = future.result()
                    if locale == 'ar' and options['normalize_arabic']:
                        from cms.content.arabic_article_normalize import normalize_blog_article
                        row = normalize_blog_article(row)
                    post = posts.setdefault(slug, {'slug': slug, 'sources': {}})
                    post[locale] = row
                    post['sources'][locale] = evidence
                    report['articles'].append(stats)
                except Exception as exc:
                    report['gaps'].append({'slug': slug, 'locale': locale, 'reason': str(exc)})
                if index % 20 == 0 or index == len(jobs):
                    self.stdout.write(f'Fetched {index}/{len(jobs)}; gaps={len(report["gaps"])}')
                    self.stdout.flush()
        Path(options['report']).write_text(json.dumps(report, ensure_ascii=False, indent=2))
        if report['gaps'] or any('en' not in row for row in posts.values()):
            raise CommandError('Incomplete source scrape; existing seed unchanged. See report.')
        bundle = {'version': 2, 'scraped_at': datetime.now(timezone.utc).isoformat(),
                  'posts': [posts[slug] for slug in sorted(posts)], 'gaps': []}
        output = Path(options['output'])
        temporary = output.with_suffix(output.suffix + '.tmp')
        temporary.write_bytes(gzip.compress(json.dumps(bundle, ensure_ascii=False).encode(), mtime=0))
        temporary.replace(output)
        self.stdout.write(f'Prepared {len(posts)} complete blog posts in {output}')
