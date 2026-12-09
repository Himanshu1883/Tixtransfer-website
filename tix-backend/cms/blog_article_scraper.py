"""Scrape public 1BoxOffice /en/blog/<slug> article pages into BlogPost body HTML + S3 images."""

from __future__ import annotations

import mimetypes
import re
from datetime import datetime
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.text import slugify

from cms.blog_archive_scraper import (
    BLOG_ARCHIVE_ORIGIN,
    _is_cms_s3_url,
    import_blog_image_to_s3,
    scrape_blog_archive_cards,
)
from cms.event_bg_scraper import _download_image, writable_staging_dir
from cms.media_assets import asset_public_url, import_site_image_file, library_media_for_site_path
from cms.models import BlogPost
from cms.public_cache import bump_public_cache
from cms.rich_text import sanitize_blog_html

_SESSION = requests.Session()
_SESSION.headers.update(
    {
        'User-Agent': '1boxoffice-cms/1.0 (+https://1boxoffice.vercel.app/)',
        'Accept': 'text/html,application/xhtml+xml;q=0.9,*/*;q=0.8',
    }
)

_DROP_SELECTORS = (
    '.blog-article-toc',
    '.bxo-wa-card',
    '.blog-author-box',
    'style',
    'script',
    'noscript',
    'nav',
    'form',
    '.blog-article-comments',
    '.blog-related',
)
_STOREFRONT_HREF_RE = re.compile(
    r'^https?://(?:www\.)?1boxoffice\.com(?:/(?:en|ar))?(/[^?#]*)?(?:[?#].*)?$',
    re.I,
)
_UPDATED_RE = re.compile(
    r'(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})',
    re.I,
)


def article_url(slug: str) -> str:
    return urljoin(BLOG_ARCHIVE_ORIGIN, f'/en/blog/{slug.strip("/")}')


def fetch_article_page(slug: str, *, timeout: int = 40) -> str:
    response = _SESSION.get(article_url(slug), timeout=timeout, allow_redirects=True)
    response.raise_for_status()
    return response.text


def rewrite_storefront_href(href: str) -> str:
    href = (href or '').strip()
    match = _STOREFRONT_HREF_RE.match(href)
    if not match:
        return href
    path = match.group(1) or '/'
    if path.startswith('/blog/page/'):
        return path
    return path or '/'


def blog_article_image_library_path(slug: str, index: int, ext: str = '.jpg') -> str:
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', (slug or '').strip())[:200]
    ext = ext if ext.startswith('.') else f'.{ext}'
    return f'blog/articles/{safe or "post"}/{index:02d}{ext}'


def import_article_image_to_s3(
    slug: str,
    source_url: str,
    index: int,
    *,
    force: bool = False,
    alt_text: str = '',
) -> str | None:
    source_url = (source_url or '').strip()
    if not source_url:
        return None
    if _is_cms_s3_url(source_url) and not force:
        return source_url
    library_path = blog_article_image_library_path(slug, index)
    existing = library_media_for_site_path(library_path)
    if existing and not force:
        return asset_public_url(existing, None)

    downloaded = _download_image(source_url)
    if not downloaded:
        return source_url if source_url.startswith('http') else None
    content, content_type = downloaded
    ext = mimetypes.guess_extension(content_type) or '.jpg'
    if ext == '.jpe':
        ext = '.jpg'
    library_path = blog_article_image_library_path(slug, index, ext)
    tmp = writable_staging_dir('tmp-blog-articles') / f'{slugify(slug)[:60] or "post"}-{index:02d}{ext}'
    tmp.write_bytes(content)
    try:
        asset, _created = import_site_image_file(
            tmp,
            library_path,
            force=True,
            alt_text=(alt_text or slug)[:255],
        )
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    public_url = asset_public_url(asset, None)
    if public_url:
        return public_url
    uploaded = SimpleUploadedFile(name=tmp.name, content=content, content_type=content_type)
    from cms.media_assets import persist_cms_media

    asset = persist_cms_media(
        uploaded,
        seo_filename=f'{slugify(slug)[:80]}-{index:02d}',
        alt_text=(alt_text or slug)[:255],
    )
    asset.library_path = library_path
    asset.save(update_fields=['library_path', 'updated_at'])
    return asset_public_url(asset, None)


def _meta(soup: BeautifulSoup, *keys: str) -> str:
    for key in keys:
        node = soup.find('meta', attrs={'property': key}) or soup.find('meta', attrs={'name': key})
        content = (node.get('content') if node else '') or ''
        if content.strip():
            return content.strip()
    return ''


def _absolute_src(src: str) -> str:
    src = (src or '').strip()
    if src.startswith('//'):
        return f'https:{src}'
    if src.startswith('/'):
        return urljoin(BLOG_ARCHIVE_ORIGIN, src)
    return src


def _drop_chrome(root: Tag) -> None:
    for selector in _DROP_SELECTORS:
        for node in root.select(selector):
            node.decompose()


_FAQ_NUMBER_RE = re.compile(r'^\s*\d+\s*[.)]\s*')


def _faq_details(maker: BeautifulSoup, details: Tag) -> Tag:
    heading_src = details.select_one('.panel-title, h3, summary')
    question = _FAQ_NUMBER_RE.sub('', heading_src.get_text(' ', strip=True) if heading_src else '')
    answers: list[str] = []
    for node in details.select('.panel-collapse p, .list-group-item p, .panel-collapse li'):
        text = node.get_text(' ', strip=True)
        if text and text != question and text not in answers:
            answers.append(text)
    item = maker.new_tag('details')
    summary = maker.new_tag('summary')
    summary.string = question
    item.append(summary)
    for text in answers:
        paragraph = maker.new_tag('p')
        paragraph.string = text
        item.append(paragraph)
    return item


def _convert_faqs(maker: BeautifulSoup, root: Tag) -> None:
    """Accordion FAQs -> one ``div.blog-faq`` of ``<details><summary>`` items per group."""
    done: set[int] = set()
    for details in list(root.find_all('details')):
        if id(details) in done:
            continue
        group = details.find_parent(class_=['ticket_accordion', 'panel-group'])
        if group is None or group is root:
            group = details
        items = group.find_all('details') if group is not details else [details]
        done.update(id(item) for item in items)
        wrapper = maker.new_tag('div', attrs={'class': 'blog-faq'})
        for item in items:
            wrapper.append(_faq_details(maker, item))
        group.replace_with(wrapper)


def _convert_steps(maker: BeautifulSoup, root: Tag) -> None:
    """Numbered step cards -> ``ol.blog-steps`` (consecutive cards share one list)."""
    for step in list(root.select('.sub_united_tickets')):
        if step.parent is None:
            continue
        group = [step]
        sibling = step.find_next_sibling()
        while sibling is not None and 'sub_united_tickets' in (sibling.get('class') or []):
            group.append(sibling)
            sibling = sibling.find_next_sibling()
        ol = maker.new_tag('ol', attrs={'class': 'blog-steps'})
        for card in group:
            # Some source cards nest an empty step inside the number badge.
            # Its .serial_txt must not hide the real, direct-child explanation.
            text_node = card.find(class_='serial_txt', recursive=False) or card.select_one('.serial_txt') or card
            li = maker.new_tag('li')
            title = text_node.find('strong')
            rest = text_node.get_text(' ', strip=True)
            if title:
                label = title.get_text(' ', strip=True)
                rest = rest.replace(label, '', 1).strip()
                strong = maker.new_tag('strong')
                strong.string = label
                li.append(strong)
                if rest:
                    li.append(' ' + rest)
            else:
                li.string = rest
            ol.append(li)
        step.replace_with(ol)
        for card in group[1:]:
            card.decompose()


def _convert_callouts(maker: BeautifulSoup, root: Tag) -> None:
    for box in root.select('.boxo-article-summary'):
        box.name = 'div'
        box['class'] = ['blog-summary']
    for cta in root.select('.boxo-cta-button'):
        anchor = cta.find('a', href=True)
        if anchor is None:
            cta.decompose()
            continue
        paragraph = maker.new_tag('p', attrs={'class': 'blog-cta'})
        link = maker.new_tag('a', href=anchor['href'])
        link.string = anchor.get_text(' ', strip=True)
        paragraph.append(link)
        cta.replace_with(paragraph)
    for note in root.select('.eeat-citation'):
        paragraph = maker.new_tag('p', attrs={'class': 'blog-sources'})
        paragraph.string = note.get_text(' ', strip=True)
        note.replace_with(paragraph)


def _author_bio(soup: BeautifulSoup) -> str:
    box = soup.select_one('.blog-author-box .author-content') or soup.select_one('.blog-author-box')
    if box is None:
        return ''
    for paragraph in box.find_all('p', recursive=False) or box.find_all('p'):
        classes = paragraph.get('class') or []
        if 'blog-author-role' in classes or 'blog-author-name' in classes:
            continue
        text = paragraph.get_text(' ', strip=True)
        if text:
            return text
    return ''


def _rewrite_links_and_images(root: Tag) -> None:
    for anchor in root.select('a[href]'):
        href = rewrite_storefront_href(anchor.get('href') or '')
        if href:
            anchor['href'] = href
        else:
            del anchor['href']
    for img in root.select('img'):
        src = _absolute_src(img.get('src') or img.get('data-src') or '')
        if src:
            img['src'] = src
        for attr in list(img.attrs):
            if attr not in {'src', 'alt'}:
                del img[attr]


def preserve_blog_faq_headings(html: str) -> str:
    """Keep the source FAQ question heading semantics inside accessible accordions."""
    soup = BeautifulSoup(html or '', 'html.parser')
    for summary in soup.select('.blog-faq details > summary'):
        if summary.find(['h2', 'h3', 'h4', 'h5', 'h6']):
            continue
        heading = soup.new_tag('h3')
        for child in list(summary.contents):
            heading.append(child.extract())
        summary.append(heading)
    return sanitize_blog_html(str(soup))


def parse_blog_article_html(html: str, slug: str) -> dict[str, Any]:
    soup = BeautifulSoup(html or '', 'html.parser')
    article = soup.select_one('article.blog-article-body') or soup.select_one('article')
    title_node = soup.select_one('h1.blog-article-title') or soup.find('h1')
    title = title_node.get_text(' ', strip=True) if title_node else ''
    standfirst = soup.select_one('.blog-article-standfirst')
    excerpt = standfirst.get_text(' ', strip=True) if standfirst else ''
    author_node = soup.select_one('.blog-article-author-name, .blog-author-name')
    author = author_node.get_text(' ', strip=True) if author_node else ''
    seo_title = re.sub(r'\s*\|\s*1BoxOffice\s*$', '', _meta(soup, 'og:title', 'twitter:title'), flags=re.I)
    seo_description = _meta(soup, 'og:description', 'description', 'twitter:description')[:320]
    hero = _absolute_src(_meta(soup, 'og:image', 'twitter:image'))
    published_at = None
    updated = soup.select_one('.blog-article-updated')
    if updated:
        match = _UPDATED_RE.search(updated.get_text(' ', strip=True))
        if match:
            published_at = datetime.strptime(
                f'{match.group(1)} {match.group(2)} {match.group(3)}',
                '%d %B %Y',
            ).date()

    author_bio = _author_bio(soup)
    blocks = []
    if article:
        _drop_chrome(article)
        _convert_faqs(soup, article)
        _convert_steps(soup, article)
        _convert_callouts(soup, article)
        contents = article.select('.blog-article-content')
        sources = contents or [article]
        for block in sources:
            _rewrite_links_and_images(block)
            html_block = ''.join(str(child) for child in block.children).strip()
            if html_block:
                blocks.append(html_block)
    content_html = preserve_blog_faq_headings('\n'.join(blocks))
    return {
        'slug': slug,
        'title': title,
        'excerpt': excerpt,
        'author_name': author,
        'author_bio': author_bio,
        'seo_title': seo_title or title,
        'seo_description': seo_description or excerpt[:320],
        'hero_image_url': hero,
        'published_at': published_at,
        'content_html': content_html,
    }


def _replace_content_images(html: str, slug: str, *, force: bool = False) -> str:
    soup = BeautifulSoup(html or '', 'html.parser')
    for index, img in enumerate(soup.select('img'), start=1):
        src = (img.get('src') or '').strip()
        if not src:
            img.decompose()
            continue
        uploaded = import_article_image_to_s3(
            slug,
            src,
            index,
            force=force,
            alt_text=(img.get('alt') or slug)[:255],
        )
        if uploaded:
            img['src'] = uploaded
    return sanitize_blog_html(str(soup))


def listing_article_slugs(*, limit: int = 5) -> list[str]:
    existing = list(
        BlogPost.objects.filter(is_published=True)
        .order_by('-published_at', 'sort_order', 'id')
        .values_list('slug', flat=True)[: max(1, int(limit or 5))]
    )
    if existing:
        return existing
    cards = scrape_blog_archive_cards(max_pages=1)
    slugs = [row['slug'] for row in cards if not row.get('is_featured')]
    return slugs[: max(1, int(limit or 5))]


def upsert_blog_article(
    row: dict[str, Any],
    *,
    force: bool = False,
    skip_images: bool = False,
) -> tuple[BlogPost, str]:
    slug = row['slug']
    post = BlogPost.objects.filter(slug=slug).first()
    created = post is None
    if created:
        post = BlogPost(slug=slug, title=row.get('title') or slug, is_published=True)

    if post.content_html and not force:
        return post, 'skipped'

    content_html = row.get('content_html') or ''
    if content_html and not skip_images:
        content_html = _replace_content_images(content_html, slug, force=force)

    hero = (row.get('hero_image_url') or '').strip()
    if hero and not skip_images and (force or created or not _is_cms_s3_url(post.image_url or '')):
        uploaded = import_blog_image_to_s3(slug, hero, force=force, alt_text=row.get('title') or slug)
        if uploaded:
            post.image_url = uploaded
    elif hero and (force or not post.image_url):
        post.image_url = hero

    if row.get('title'):
        post.title = row['title']
    if row.get('excerpt') and (force or not post.excerpt):
        post.excerpt = row['excerpt']
    if row.get('author_name'):
        post.author_name = row['author_name'][:128]
    if row.get('author_bio') and (force or not post.author_bio):
        post.author_bio = row['author_bio']
    if row.get('seo_title') and (force or not post.seo_title):
        post.seo_title = row['seo_title'][:255]
    if row.get('seo_description') and (force or not post.seo_description):
        post.seo_description = row['seo_description'][:320]
    if row.get('published_at') and (force or not post.published_at):
        post.published_at = row['published_at']
    for field in ('category_slug', 'category_label', 'topic_label'):
        if row.get(field) and (force or not getattr(post, field)):
            setattr(post, field, row[field])
    post.content_html = content_html
    post.is_published = True
    if not post.href:
        post.href = f'/blog/{slug}'
    post.save()
    return post, 'created' if created else 'updated'


def import_blog_articles(
    slugs: list[str],
    *,
    force: bool = False,
    skip_images: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for slug in slugs:
        try:
            html = fetch_article_page(slug)
            rows.append(parse_blog_article_html(html, slug))
        except requests.RequestException as exc:
            errors.append(f'{slug}: {exc}')
    if dry_run:
        return {'parsed': len(rows), 'errors': errors, 'rows': rows, 'created': 0, 'updated': 0, 'skipped': 0}

    created = updated = skipped = 0
    for row in rows:
        _post, status = upsert_blog_article(row, force=force, skip_images=skip_images)
        if status == 'created':
            created += 1
        elif status == 'updated':
            updated += 1
        else:
            skipped += 1
    if created or updated:
        bump_public_cache()
    return {
        'parsed': len(rows),
        'created': created,
        'updated': updated,
        'skipped': skipped,
        'errors': errors,
        'rows': rows,
    }
