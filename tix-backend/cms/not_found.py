"""Record actual backend 404s and server-reported storefront not-found renders."""
from __future__ import annotations

import hashlib
import logging
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from cms.models import NotFoundURL, SEORouteRule, SitePage

logger = logging.getLogger(__name__)
SUGGESTIONS = {
    'missing_route': 'Check the URL spelling and inbound links. Restore the route or redirect to an equivalent published page.',
    'unpublished': 'Review the page in the CMS. Publish it when ready, or remove links to the unpublished URL.',
    'missing_media': 'Check the media library and storage file. Replace the broken image reference or restore the missing file.',
    'intentional': 'Confirm that removal is still intended. Update internal links that point to this URL.',
    'pagination': 'Update links to use the pagination URLs returned by the API.',
    'published_route': 'The CMS page is published. Check the storefront route, locale availability and API response.',
    'not_found': 'Check that the requested record exists and is available for this route and language.',
}


def safe_path(value, *, query=True):
    """Retain routing evidence, never query tokens, account IDs or webhook secrets."""
    try:
        parsed = urlsplit(str(value or '')[:8192])
    except ValueError:
        return ''
    path = parsed.path
    if not path.startswith('/') or path.startswith('//') or '\\' in unquote(path):
        return ''
    if any(ord(char) < 32 for char in unquote(path)):
        return ''
    private = re.match(r'^(/(?:en/|ar/)?(?:api/(?:cms/my-account|auth|webhooks|cart|bookings|orders)|tickets|go-to-cart|reset-password|my-account|account|checkout))(?:/|$)', path)
    if private:
        return private.group(1) + '/[redacted]'
    allowed = []
    if query:
        try:
            pairs = parse_qsl(parsed.query[:2048], max_num_fields=100)
        except ValueError:
            pairs = []
        for key, val in pairs:
            if key in ('page', 'events_page', 'per_page') and re.fullmatch(r'\d{1,9}', val):
                allowed.append((key, val))
            elif key in ('lang', 'locale') and val in ('en', 'ar'):
                allowed.append((key, val))
    suffix = '?' + urlencode(sorted(set(allowed))) if allowed else ''
    return path[:1900] + suffix


def diagnose(path, source, *, matched=True, message=''):
    raw_path = urlsplit(path).path
    if raw_path.startswith(('/images/', '/media/', '/assets/', '/_next/')):
        return 'missing_media', 'The requested image or static file returned 404.'
    if source == 'storefront':
        from cms.seo_routes import page_for_path
        rule = SEORouteRule.objects.filter(source_path=raw_path, enabled=True, status_code__in=(404, 410)).first()
        if rule:
            return 'intentional', rule.reason or 'An enabled route rule removes this page.'
        page = page_for_path(raw_path)
        if page and not page.is_published:
            return 'unpublished', 'The CMS route exists, but its page is unpublished.'
        if page:
            return 'published_route', 'The storefront rendered its not-found page for a published CMS route.'
        return 'missing_route', 'The storefront rendered its not-found page; no CMS route is registered for this path.'
    if not matched:
        return 'missing_route', 'No Django URL pattern matches this path.'
    if 'page' in message.lower() and ('pagination' in message.lower() or 'results page' in message.lower() or 'event page' in message.lower()):
        return 'pagination', message[:500]
    slug = raw_path.rstrip('/').rsplit('/', 1)[-1]
    if raw_path.startswith('/api/cms/') and SitePage.objects.filter(slug=slug, is_published=False).exists():
        return 'unpublished', 'A CMS page with this slug exists but is unpublished.'
    return 'not_found', message[:500] or 'The matched view returned 404. The record may be missing or unavailable.'


def record_not_found(path, *, source='backend', method='GET', referrer='', matched=True, message='', view_name=''):
    path = safe_path(path)
    if not path:
        return None
    cause, detail = diagnose(path, source, matched=matched, message=message)
    method = method.upper()[:10]
    fingerprint = hashlib.sha256(f'{source}\n{method}\n{path}'.encode()).hexdigest()
    now = timezone.now()
    values = {'source': source, 'path': path, 'method': method, 'cause': cause, 'detail': detail,
              'last_seen': now, 'referrer': safe_path(referrer, query=False), 'view_name': view_name[:160]}
    with transaction.atomic():
        row, created = NotFoundURL.objects.get_or_create(fingerprint=fingerprint, defaults=values)
        if not created:
            # Conditional updates avoid losing concurrent hits. A recurrence reopens resolved URLs.
            NotFoundURL.objects.filter(pk=row.pk, state='resolved').update(state='open', resolved_at=None)
            NotFoundURL.objects.filter(pk=row.pk).update(**values, hits=F('hits') + 1)
    return row


class NotFoundMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code != 404:
            return response
        try:
            data = getattr(response, 'data', {})
            error = data.get('error', data.get('detail', '')) if isinstance(data, dict) else ''
            message = error.get('message', '') if isinstance(error, dict) else str(error)
            match = getattr(request, 'resolver_match', None)
            record_not_found(request.get_full_path(), method=request.method,
                             referrer=request.META.get('HTTP_REFERER', ''), matched=match is not None,
                             message=message, view_name=getattr(match, 'view_name', '') or '')
        except Exception:
            # Monitoring must never turn a 404 into a 500, including during migrations.
            logger.warning('Unable to record a 404 diagnostic', exc_info=True)
        return response
