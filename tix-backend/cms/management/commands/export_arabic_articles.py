"""Snapshot native source articles for the existing CMS publication workflow."""
import gzip
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from django.core.management.base import BaseCommand, CommandError

from cms.arabic_articles import apply_article
from cms.arabic_source_pairs import ARTICLE, editorial_html
from cms.models import SitePage
from cms.public_arabic_audit import findings
from cms.content.tournament_storefront_import import extract_storefront_pack


class Command(BaseCommand):
    help = 'Snapshot public Arabic editorial articles for published CMS pages; no database writes.'

    def add_arguments(self, parser):
        parser.add_argument('--output', type=Path, required=True)
        parser.add_argument('--report', type=Path, required=True)
        parser.add_argument('--snapshot-dir', type=Path, required=True)
        parser.add_argument('--page-slug', action='append')
        parser.add_argument('--workers', type=int, default=4)
        parser.add_argument('--normalize', action='store_true', help='Apply existing Arabic translations and reviewed display terms; unresolved text still fails QA.')

    def handle(self, *args, **options):
        if not 1 <= options['workers'] <= 8:
            raise CommandError('--workers must be between 1 and 8.')
        pages = SitePage.objects.filter(is_published=True).prefetch_related('sections')
        if options['page_slug']:
            pages = pages.filter(slug__in=options['page_slug'])
        jobs = []
        for page in pages:
            extra = page.extra or {}
            sources = [s.extra.get('source_url', '') for s in page.sections.all()
                       if (s.extra or {}).get('content_source') in ('1boxoffice.com', 'storefront')]
            source = next((u for u in sources if u.startswith('https://www.1boxoffice.com/en/')), '')
            if not source:
                continue
            # A scoped page keeps its own source; never collapse it onto the national article.
            href = extra.get('storefront_href', '')
            if extra.get('competition_scope') and href.startswith('/'):
                source = 'https://www.1boxoffice.com/en' + href
            jobs.append((page.slug, source.replace('/en/', '/ar/', 1)))
        options['snapshot_dir'].mkdir(parents=True, exist_ok=True)
        report = {'requested': len(jobs), 'accepted': [], 'gaps': []}
        articles = []
        if options['normalize']:
            from cms.content.arabic_article_normalize import source_dictionary, normalize_article
            names, exact = source_dictionary()

        def fetch(job):
            slug, url = job
            path = options['snapshot_dir'] / (hashlib.sha256(url.encode()).hexdigest() + '.html')
            location = path.with_suffix('.url')
            if path.exists():
                raw = path.read_bytes()
                if location.exists():
                    url = location.read_text()
            else:
                response = requests.get(url, timeout=(10, 45), allow_redirects=False)
                team = urlsplit(url).path.rsplit('/', 1)[-1].removesuffix('-tickets')
                allowed = {f'/ar/fifa-world-cup-tickets/{team}', f'/ar/football-world-cup/{team}-tickets'}
                for _ in range(2):
                    if not response.is_redirect:
                        break
                    target = urlsplit(urljoin(url, response.headers['Location']))
                    if target.scheme != 'https' or target.netloc != 'www.1boxoffice.com' or target.path not in allowed or target.query:
                        raise ValueError('Source redirects to a different identity; needs review')
                    url = target.geturl()
                    response = requests.get(url, timeout=(10, 45), allow_redirects=False)
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError('Source redirects; canonical source needs review')
                raw = response.content
                path.write_bytes(raw)
                location.write_text(url)
            html = editorial_html(raw.decode('utf-8'))
            soup = BeautifulSoup(html, 'html.parser')
            pack = extract_storefront_pack(html, slug, url, editorial_selector=ARTICLE,
                include_team_intro=True, include_shared=False, parsed_soup=soup,
                editorial_nodes=soup.find_all(class_=lambda v: v and v in ('rich-content', 'accordion-wrapper', 'max-w-none', 'prose')))
            heading = soup.find('h1')
            description = soup.find('meta', attrs={'name': 'description'})
            if not heading or not pack['source_sections']:
                raise ValueError('Missing source heading or article')
            article = {'slug': slug, 'title': heading.get_text(' ', strip=True),
                'seo_title': soup.title.get_text(' ', strip=True) if soup.title else '',
                'seo_description': description.get('content', '') if description else '',
                'source_url': url, 'sha256': hashlib.sha256(raw).hexdigest(),
                'sections': pack['source_sections'], 'faqs': pack['faqs']}
            return article

        with ThreadPoolExecutor(max_workers=options['workers']) as pool:
            futures = {pool.submit(fetch, job): job for job in jobs}
            for future in as_completed(futures):
                slug, url = futures[future]
                try:
                    article = future.result()
                    if options['normalize']:
                        article = normalize_article(article, names, exact)
                    gaps = findings(apply_article({'id': 0, 'sections': [{'key': 'hero'}]}, article))
                    # Preserve raw candidate articles for review, never silently approve English.
                    articles.append(article)
                    if gaps:
                        report['gaps'].append({'slug': slug, 'url': url, 'untranslated': gaps})
                    else:
                        report['accepted'].append(slug)
                except (requests.RequestException, ValueError, KeyError) as exc:
                    report['gaps'].append({'slug': slug, 'url': url, 'error': str(exc)})
                completed = len(report['accepted']) + len(report['gaps'])
                if completed % 25 == 0:
                    self.stdout.write(f'{completed}/{len(jobs)} sources checked')
                    self.stdout.flush()
                options['report'].write_text(json.dumps(report, ensure_ascii=False, indent=2))
        pack = {'version': 1, 'locale': 'ar', 'origin': 'https://www.1boxoffice.com',
                'pages': sorted(articles, key=lambda a: a['slug'])}
        raw = (json.dumps(pack, ensure_ascii=False, sort_keys=True) + '\n').encode()
        options['output'].write_bytes(gzip.compress(raw, mtime=0) if options['output'].suffix == '.gz' else raw)
        self.stdout.write(f'{len(articles)} articles saved; {len(report["gaps"])} require review.')
        if report['gaps']:
            raise CommandError('Source gaps recorded; candidates must pass load_articles before publication.')
