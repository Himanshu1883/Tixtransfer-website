"""Blog post queryset helpers and API serialization."""

from __future__ import annotations

import re
from datetime import date

from django.db.models import Q, QuerySet

from cms.models import BlogPost
from cms.pages.directory_lazy import _clamp_positive_int
from cms.site_images import rewrite_image_urls

_HTML_SRC_RE = re.compile(r'(<img\b[^>]*\bsrc=")([^"]+)(")', re.I)

BLOG_DEFAULT_PER_PAGE = 9
BLOG_MAX_PER_PAGE = 50


def blog_grid_per_page() -> int:
    """Posts per grid page: articles section extra.per_page, else 9."""
    from cms.models import PageSection

    extra = (
        PageSection.objects.filter(page__slug='blog', key='articles')
        .values_list('extra', flat=True)
        .first()
    )
    raw = extra.get('per_page') if isinstance(extra, dict) else None
    return _clamp_positive_int(raw, BLOG_DEFAULT_PER_PAGE, maximum=BLOG_MAX_PER_PAGE)


def _format_published(value: date | None) -> str:
    if not value:
        return ''
    return value.strftime('%d %B %Y').lstrip('0')


def blog_pagination_items(current: int, total: int) -> list[int | str]:
    """Compact pager items: first, last, current ±1, ellipses — never every page number."""
    if total <= 1:
        return [1] if total == 1 else []
    if total <= 7:
        return list(range(1, total + 1))
    pages = {1, total}
    if current <= 3:
        pages.update((2, 3, 4))
    elif current >= total - 2:
        pages.update((total - 3, total - 2, total - 1))
    else:
        pages.update((current - 1, current, current + 1))
    ordered = sorted(p for p in pages if 1 <= p <= total)
    items: list[int | str] = []
    previous = 0
    for page in ordered:
        if previous and page - previous > 1:
            items.append('ellipsis')
        items.append(page)
        previous = page
    return items


def rewrite_html_image_urls(html: str, request) -> str:
    """Rewrite ``<img src>`` values in stored article HTML through the CMS media helper."""
    if not html:
        return ''

    def _replace(match: re.Match[str]) -> str:
        return f'{match.group(1)}{rewrite_image_urls(match.group(2), request)}{match.group(3)}'

    return _HTML_SRC_RE.sub(_replace, html)


def serialize_blog_post(post: BlogPost, request) -> dict:
    from cms.blog_translations import blog_locale_values
    translated = blog_locale_values(post, getattr(request, 'locale', 'en'))
    href = post.href or f'/blog/{post.slug}'
    return {
        'id': str(post.id),
        'slug': post.slug,
        'title': translated['title'],
        'excerpt': translated['excerpt'],
        'href': href,
        'image_url': rewrite_image_urls(post.image_url, request),
        'badge': translated['category_label'],
        'category': {
            'slug': post.category_slug,
            'label': translated['category_label'],
        },
        'topic_label': translated['topic_label'],
        'published_at': post.published_at.isoformat() if post.published_at else '',
        'date': _format_published(post.published_at),
        'is_featured': post.is_featured,
    }


def blog_read_minutes(post: BlogPost) -> int:
    from cms.rich_text import rich_text_to_plain_text

    text = rich_text_to_plain_text(post.content_html) if post.content_html else post.excerpt
    words = len((text or '').split())
    return max(1, round(words / 200)) if words else 0


def serialize_blog_post_detail(post: BlogPost, request) -> dict:
    from cms.blog_translations import blog_locale_values
    translated = blog_locale_values(post, getattr(request, 'locale', 'en'))
    from cms.blog_translations import blog_alternates
    alternates = blog_alternates(post)
    related_qs = BlogPost.objects.filter(is_published=True).exclude(pk=post.pk)
    if post.category_slug:
        related_qs = related_qs.filter(category_slug=post.category_slug)
    related = list(related_qs.order_by('-published_at', 'sort_order', 'id')[:3])
    if len(related) < 3:
        extra = (
            BlogPost.objects.filter(is_published=True)
            .exclude(pk__in=[post.pk, *[row.pk for row in related]])
            .order_by('-published_at', 'sort_order', 'id')[: 3 - len(related)]
        )
        related.extend(extra)
    return {
        **serialize_blog_post(post, request),
        'content_html': rewrite_html_image_urls(translated['content_html'], request),
        'content_modified_at': _editorial_modified(post),
        'author': translated['author_name'],
        # Slug from the source name: /blog/author/<slug> is the same URL in every language.
        'author_slug': author_slug(post.author_name),
        'author_bio': translated['author_bio'],
        'author_socials': site_social_links(),
        'read_minutes': blog_read_minutes(post),
        'seo': {
            'alternates': alternates,
            'robots': 'noindex, follow' if getattr(request, 'locale', 'en') == 'ar' and not alternates else 'index, follow',
            'title': translated['seo_title'] or translated['title'],
            'description': translated['seo_description'] or translated['excerpt'],
            'image_url': rewrite_image_urls(post.image_url, request),
        },
        'related': [serialize_blog_post(row, request) for row in related],
    }


def blog_posts_queryset(request) -> QuerySet[BlogPost]:
    qs = BlogPost.objects.filter(is_published=True)
    category = (request.query_params.get('category') or '').strip()
    if category:
        qs = qs.filter(category_slug=category)
    query = (request.query_params.get('q') or request.query_params.get('search') or '').strip()
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(excerpt__icontains=query))
    return qs.order_by('-published_at', 'sort_order', 'id')


def featured_blog_post() -> BlogPost | None:
    return BlogPost.objects.filter(is_published=True, is_featured=True).order_by('-published_at', 'sort_order', 'id').first()


def paginated_blog_posts_payload(request) -> dict:
    has_filters = bool((request.query_params.get('category') or '').strip()) or bool(
        (request.query_params.get('q') or request.query_params.get('search') or '').strip()
    )
    featured = featured_blog_post()
    qs = blog_posts_queryset(request)
    # The featured story is separate only in the unfiltered archive. Search and
    # category results must include it, and legacy extra featured rows stay visible.
    if featured and not has_filters:
        qs = qs.exclude(pk=featured.pk)
    total = qs.count()
    page = _clamp_positive_int(request.query_params.get('page'), 1)
    per_page = _clamp_positive_int(
        request.query_params.get('per_page'),
        blog_grid_per_page(),
        maximum=BLOG_MAX_PER_PAGE,
    )
    start = (page - 1) * per_page
    end = min(start + per_page, total)
    total_pages = (total + per_page - 1) // per_page if per_page else 0

    rows = list(qs[start:end])
    show_featured = featured and page == 1 and not has_filters
    return {
        'featured': serialize_blog_post(featured, request) if show_featured and featured else None,
        'posts': [serialize_blog_post(row, request) for row in rows],
        'meta': {
            'pagination': {
                'page': page,
                'per_page': per_page,
                'total': total,
                'total_pages': total_pages,
                'has_next': page < total_pages,
                'has_previous': page > 1,
            },
            'filters': {
                'category': (request.query_params.get('category') or '').strip(),
                'q': (request.query_params.get('q') or request.query_params.get('search') or '').strip(),
            },
        },
    }


def homepage_blog_items(limit: int = 3, *, locale: str = 'en') -> list[dict]:
    """Latest published posts for the homepage guides section. Replaces placeholder cards."""
    posts = BlogPost.objects.filter(is_published=True).order_by('-published_at', '-id')[:limit]
    items = []
    from cms.blog_translations import blog_locale_values
    for index, post in enumerate(posts):
        translated = blog_locale_values(post, locale)
        items.append(
            {
                'id': post.pk,
                'title': translated['title'],
                'subtitle': '',
                'body': translated['excerpt'] or '',
                'slug': post.slug,
                'href': post.href or f'/blog/{post.slug}',
                'image_url': post.image_url or '',
                'bg_image': '',
                'badge': translated['category_label'] or '',
                'is_visible': True,
                'sort_order': index,
                'extra': {'date': post.published_at.strftime('%d %B %Y') if post.published_at else '', 'published_at': post.published_at.isoformat() if post.published_at else '', 'category': translated['category_label'] or ''},
            }
        )
    return items


def _editorial_modified(post):
    from cms.content_dates import content_date
    value=content_date('cms.blogpost',post.pk)
    return value.isoformat() if value else ''


def author_slug(name: str) -> str:
    """SEO task 21: the author page slug for /blog/author/<slug> ('' when the post has no author)."""
    from django.utils.text import slugify
    return slugify(name or '', allow_unicode=False) or ''


def blog_author_payload(slug: str, request) -> dict | None:
    """The author page: name, bio and their published posts (newest first); None when no published
    post has this author. Authors are the posts' author_name, so no separate record is needed."""
    posts = [post for post in BlogPost.objects.filter(is_published=True).exclude(author_name='').order_by('-published_at', 'id')
             if author_slug(post.author_name) == slug]
    if not posts:
        return None
    with_bio = next((post for post in posts if post.author_bio), posts[0])
    return {
        'slug': slug,
        'name': posts[0].author_name,
        'bio': with_bio.author_bio,
        'socials': site_social_links(),
        'posts': [serialize_blog_post(post, request) for post in posts],
    }


def site_social_links() -> list[dict[str, str]]:
    """Visible CMS social-menu links (Facebook, Instagram, X, …) for author cards."""
    from cms.models import NavMenu

    menu = (
        NavMenu.objects.filter(key='social', is_visible=True)
        .prefetch_related('items')
        .order_by('id')
        .first()
    )
    if menu is None:
        return []
    rows: list[dict[str, str]] = []
    for item in menu.items.filter(is_visible=True, parent__isnull=True).order_by('sort_order', 'id'):
        href = (item.href or '').strip()
        if not href:
            continue
        extra = item.extra or {}
        rows.append({
            'name': item.label,
            'href': href,
            'network': str(extra.get('network') or item.label or '').strip(),
        })
    return rows
