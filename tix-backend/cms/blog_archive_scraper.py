"""Scrape the public 1BoxOffice /blog archive into ``BlogPost`` rows + S3 card images."""

from __future__ import annotations

import html as html_lib
import mimetypes
import re
from datetime import datetime
from typing import Any
from urllib.parse import urljoin

import requests
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.text import slugify

from cms.event_bg_scraper import _download_image, writable_staging_dir
from cms.media_assets import asset_public_url, import_site_image_file, library_media_for_site_path
from cms.models import BlogPost, PageSection, SitePage
from cms.place_directory_images import _apply_section_image, download_remote_image
from cms.public_cache import bump_public_cache

BLOG_PAGE_SLUG = 'blog'
BLOG_HERO_LIBRARY_PATH = 'more-tickets/blog/hero.jpg'
BLOG_HERO_REMOTE_URL = (
    'https://upload.wikimedia.org/wikipedia/commons/thumb/e/ed/'
    'Manchester_United_Old_Trafford.jpg/1920px-Manchester_United_Old_Trafford.jpg'
)

BLOG_ARCHIVE_ORIGIN = 'https://www.1boxoffice.com'
BLOG_LISTING_PATH = '/en/blog'
BLOG_DEFAULT_MAX_PAGES = 40

_SESSION = requests.Session()
_SESSION.headers.update(
    {
        'User-Agent': '1boxoffice-cms/1.0 (+https://1boxoffice.vercel.app/)',
        'Accept': 'text/html,application/xhtml+xml;q=0.9,*/*;q=0.8',
    }
)

_SKIP_SLUG_PREFIXES = ('topic/', 'page/', 'rss')

_CATEGORY_BY_LABEL = {
    'ticket buying guides': ('ticket-buying-guides', 'Ticket Buying Guides'),
    'football world cup': ('football-world-cup', 'Football World Cup'),
    'english premier league': ('premier-league', 'English Premier League'),
    'premier league': ('premier-league', 'English Premier League'),
    'stadiums & venues': ('stadium-guides', 'Stadiums & Venues'),
    'stadiums and venues': ('stadium-guides', 'Stadiums & Venues'),
    'fan guides': ('fan-guides', 'Fan Guides'),
}

_TOPIC_LABELS = {
    'fan experience & culture',
    'live events & other sports',
    'serie a',
    'legends',
    'football',
    'posts',
}

_GRID_CARD_RE = re.compile(
    r'<a[^>]+href="(?P<href>/en/blog/[^"#?]+)"[^>]*>\s*<article[^>]*>(?P<body>.*?)</article>\s*</a>',
    re.I | re.S,
)
_FEATURED_CARD_RE = re.compile(
    r'<a class="[^"]*grid md:grid-cols-2[^"]*"[^>]+href="(?P<href>/en/blog/[^"#?]+)"[^>]*>(?P<body>.*?)</a>',
    re.I | re.S,
)
_IMG_RE = re.compile(r'<img[^>]+(?:src|data-src)="(?P<src>https?://[^"]+)"', re.I)
_H2_RE = re.compile(r'<h2[^>]*>(?P<title>.*?)</h2>', re.I | re.S)
_H4_RE = re.compile(r'<h4[^>]*>(?P<title>.*?)</h4>', re.I | re.S)
_EXCERPT_RE = re.compile(
    r'<p class="text-sm text-slate-500[^"]*"[^>]*>(?P<excerpt>.*?)</p>',
    re.I | re.S,
)
_OVERLAY_RE = re.compile(
    r'bg-black/60[^>]*>\s*(?P<label>.*?)\s*</span>',
    re.I | re.S,
)
_BADGE_RE = re.compile(
    r'bg-\[#DCFCE5\][^>]*>\s*(?P<label>.*?)\s*</span>',
    re.I | re.S,
)
_DATE_RE = re.compile(
    r'(?:lucide-calendar-days|>)[^<]*</svg>\s*(?P<date>\d{1,2}\s+[A-Za-z]+\s+\d{4})',
    re.I | re.S,
)
_DATE_ALT_RE = re.compile(r'(?P<date>\d{1,2}\s+[A-Za-z]+\s+\d{4})')
_TAG_RE = re.compile(r'<[^>]+>')


def _plain(value: str) -> str:
    text = html_lib.unescape(_TAG_RE.sub('', value or ''))
    return re.sub(r'\s+', ' ', text).strip()


def _slug_from_href(href: str) -> str:
    path = (href or '').split('?', 1)[0].rstrip('/')
    slug = path.rsplit('/', 1)[-1].strip()
    return slugify(slug)[:120] or slug[:120]


def _is_article_href(href: str) -> bool:
    href = (href or '').split('?', 1)[0].rstrip('/')
    if not href.startswith('/en/blog/'):
        return False
    rest = href[len('/en/blog/') :]
    if not rest or rest.startswith(_SKIP_SLUG_PREFIXES):
        return False
    return True


def _parse_date(text: str):
    raw = (text or '').strip()
    if not raw:
        return None
    for fmt in ('%d %B %Y', '%d %b %Y'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _classify(overlay: str, badge: str, title: str) -> tuple[str, str, str]:
    overlay_l = overlay.casefold()
    badge_l = badge.casefold()
    title_l = title.casefold()
    topic = overlay if overlay_l not in _TOPIC_LABELS.union({'posts', ''}) and overlay_l not in _CATEGORY_BY_LABEL else overlay
    if overlay_l in _TOPIC_LABELS and overlay_l != 'posts':
        topic = overlay
    elif overlay_l in _CATEGORY_BY_LABEL:
        topic = overlay
    elif overlay_l in {'', 'posts'}:
        topic = ''

    for label in (overlay_l, badge_l):
        if label in _CATEGORY_BY_LABEL:
            slug, name = _CATEGORY_BY_LABEL[label]
            return slug, name, topic

    if 'world cup' in title_l or 'fifa' in title_l:
        return 'football-world-cup', 'Football World Cup', topic or overlay
    if any(word in title_l for word in ('premier league', 'hospitality', 'old trafford', 'anfield', 'emirates')):
        if 'hospitality' in title_l:
            return 'premier-league', 'English Premier League', topic or overlay
        if 'seat' in title_l or 'stadium' in title_l:
            return 'stadium-guides', 'Stadiums & Venues', topic or overlay
    if 'ticket' in title_l:
        return 'ticket-buying-guides', 'Ticket Buying Guides', topic or overlay
    if 'stadium' in title_l or 'seat' in title_l:
        return 'stadium-guides', 'Stadiums & Venues', topic or overlay
    return 'fan-guides', 'Fan Guides', topic or overlay


def _card_from_match(href: str, body: str, *, is_featured: bool = False) -> dict[str, Any] | None:
    if not _is_article_href(href):
        return None
    slug = _slug_from_href(href)
    if not slug:
        return None
    img = _IMG_RE.search(body)
    title_m = _H2_RE.search(body) if is_featured else _H4_RE.search(body)
    if not title_m:
        title_m = _H2_RE.search(body) or _H4_RE.search(body)
    excerpt_m = _EXCERPT_RE.search(body)
    overlay_m = _OVERLAY_RE.search(body)
    badge_m = _BADGE_RE.search(body)
    date_m = _DATE_RE.search(body) or _DATE_ALT_RE.search(body)
    title = _plain(title_m.group('title') if title_m else '')
    if not title:
        return None
    overlay = _plain(overlay_m.group('label') if overlay_m else '')
    badge = _plain(badge_m.group('label') if badge_m else '')
    category_slug, category_label, topic_label = _classify(overlay, badge, title)
    image_url = (img.group('src') if img else '').strip()
    return {
        'slug': slug,
        'title': title[:255],
        'excerpt': _plain(excerpt_m.group('excerpt') if excerpt_m else ''),
        'href': f'/blog/{slug}',
        'image_url': image_url,
        'category_slug': category_slug,
        'category_label': category_label,
        'topic_label': topic_label[:128],
        'published_at': _parse_date(date_m.group('date') if date_m else ''),
        'is_featured': is_featured,
        'is_published': True,
    }


def parse_blog_listing_html(html: str) -> list[dict[str, Any]]:
    """Extract featured + grid cards from an official /blog listing page."""
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _FEATURED_CARD_RE.finditer(html or ''):
        card = _card_from_match(match.group('href'), match.group('body'), is_featured=True)
        if card and card['slug'] not in seen:
            seen.add(card['slug'])
            rows.append(card)
    for match in _GRID_CARD_RE.finditer(html or ''):
        card = _card_from_match(match.group('href'), match.group('body'), is_featured=False)
        if card and card['slug'] not in seen:
            seen.add(card['slug'])
            rows.append(card)
    return rows


def listing_url(page: int) -> str:
    if page <= 1:
        return urljoin(BLOG_ARCHIVE_ORIGIN, BLOG_LISTING_PATH)
    return urljoin(BLOG_ARCHIVE_ORIGIN, f'{BLOG_LISTING_PATH}/page/{page}')


def fetch_listing_page(page: int, *, timeout: int = 40) -> str:
    response = _SESSION.get(listing_url(page), timeout=timeout, allow_redirects=True)
    response.raise_for_status()
    return response.text


def scrape_blog_archive_cards(*, max_pages: int = BLOG_DEFAULT_MAX_PAGES) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    seen: set[str] = set()
    empty_streak = 0
    last_page = max(1, int(max_pages or BLOG_DEFAULT_MAX_PAGES))
    for page in range(1, last_page + 1):
        try:
            html = fetch_listing_page(page)
        except requests.RequestException:
            empty_streak += 1
            if empty_streak >= 2:
                break
            continue
        rows = parse_blog_listing_html(html)
        if not rows:
            empty_streak += 1
            if empty_streak >= 2 or page > 1:
                break
            continue
        empty_streak = 0
        for row in rows:
            if row['slug'] in seen:
                continue
            seen.add(row['slug'])
            cards.append(row)
    return cards


def blog_card_library_path(slug: str, ext: str = '.jpg') -> str:
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', (slug or '').strip())[:200]
    ext = ext if ext.startswith('.') else f'.{ext}'
    return f'blog/cards/{safe or "post"}{ext}'


def _is_cms_s3_url(url: str) -> bool:
    text = (url or '').lower()
    return 'listmyticket.s3' in text or '/backend-uploads/v3/cms/' in text


def import_blog_image_to_s3(slug: str, source_url: str, *, force: bool = False, alt_text: str = '') -> str | None:
    source_url = (source_url or '').strip()
    if not source_url:
        return None
    library_path = blog_card_library_path(slug)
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
    library_path = blog_card_library_path(slug, ext)
    tmp = writable_staging_dir('tmp-blog-cards') / f'{slugify(slug)[:80] or "post"}{ext}'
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
        seo_filename=slugify(slug)[:120],
        alt_text=(alt_text or slug)[:255],
    )
    asset.library_path = library_path
    asset.save(update_fields=['library_path', 'updated_at'])
    return asset_public_url(asset, None)


def upsert_blog_post(row: dict[str, Any], *, force: bool = False, skip_images: bool = False) -> tuple[BlogPost, bool]:
    slug = row['slug']
    image_url = (row.get('image_url') or '').strip()
    post = BlogPost.objects.filter(slug=slug).first()
    created = post is None
    if created:
        post = BlogPost(slug=slug)

    should_upload = image_url and not skip_images and (force or created or not _is_cms_s3_url(post.image_url or ''))
    if should_upload:
        uploaded = import_blog_image_to_s3(slug, image_url, force=force, alt_text=row.get('title') or slug)
        if uploaded:
            image_url = uploaded

    fields = {
        'title': row.get('title') or post.title,
        'excerpt': row.get('excerpt') if row.get('excerpt') is not None else post.excerpt,
        'href': row.get('href') or f'/blog/{slug}',
        'category_slug': row.get('category_slug') or post.category_slug,
        'category_label': row.get('category_label') or post.category_label,
        'topic_label': row.get('topic_label') if row.get('topic_label') is not None else post.topic_label,
        'published_at': row.get('published_at') or post.published_at,
        'is_published': True,
    }
    if image_url:
        fields['image_url'] = image_url
    if row.get('is_featured'):
        fields['is_featured'] = True
    elif created:
        fields['is_featured'] = False

    for key, value in fields.items():
        setattr(post, key, value)
    post.save()
    return post, created


def scrape_blog_hero_image(*, force: bool = False) -> str | None:
    """Download the blog hero photo, upload to S3, set ``blog`` page hero ``background_image_url``."""
    dest = writable_staging_dir('tmp-blog-cards') / 'hero.jpg'
    ok = download_remote_image(BLOG_HERO_REMOTE_URL, dest, force=force)
    if not ok:
        return None
    try:
        asset, _created = import_site_image_file(
            dest,
            BLOG_HERO_LIBRARY_PATH,
            force=True,
            alt_text='1BoxOffice blog hero',
        )
    finally:
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
    public_url = asset_public_url(asset, None)
    if not public_url:
        return None
    page = SitePage.objects.filter(slug=BLOG_PAGE_SLUG).first()
    if page is None:
        return public_url
    section = PageSection.objects.filter(page=page, key='hero').first()
    if section is None:
        return public_url
    _apply_section_image(section, public_url)
    bump_public_cache()
    return public_url


def import_blog_archive(
    cards: list[dict[str, Any]],
    *,
    force: bool = False,
    skip_images: bool = False,
) -> dict[str, int]:
    created = 0
    updated = 0
    featured_slug = next((row['slug'] for row in cards if row.get('is_featured')), '')
    if featured_slug:
        BlogPost.objects.filter(is_featured=True).exclude(slug=featured_slug).update(is_featured=False)

    for row in cards:
        _post, was_created = upsert_blog_post(row, force=force, skip_images=skip_images)
        if was_created:
            created += 1
        else:
            updated += 1
    if created or updated:
        bump_public_cache()
    return {'created': created, 'updated': updated, 'total': len(cards)}
