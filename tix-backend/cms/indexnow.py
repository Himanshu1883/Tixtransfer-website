"""Explicit, bounded notifications to IndexNow; never enables indexing."""
import re
from datetime import timedelta
from urllib.parse import urlsplit
import requests
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from cms.editorial import authorise, EditorialError
from cms.models import IndexNowSubmission, SEORouteRule, PageLocaleRelease, CMSWorkerRun
from cms.seo import page_config, localized_storefront_url
from cms.seo_routes import page_for_path, page_path, normalize_path
from cms.seo_reports import web_url
from cms.sitemap_eligibility import sitemap_eligibility


def configured():
    return bool(re.fullmatch(r'[a-zA-Z0-9-]{8,128}', getattr(settings, 'INDEXNOW_KEY', ''))) and settings.FRONTEND_URL.startswith('https://')


def key_file(request):
    if request.method not in ('GET', 'HEAD') or not configured():
        return HttpResponse(status=404)
    return HttpResponse(settings.INDEXNOW_KEY, content_type='text/plain; charset=utf-8', headers={'Cache-Control':'no-store'})


def eligible_urls(urls):
    if not urls or len(urls) > 100:
        raise EditorialError('Submit between 1 and 100 URLs per batch.')
    redirects = {normalize_path(p) for p in SEORouteRule.objects.filter(enabled=True).values_list('source_path', flat=True)}
    result = []
    for url in urls:
        url = web_url(url.strip(), own=True)
        parts = urlsplit(url)
        if parts.query or parts.fragment or not re.match(r'^/(en|ar)(/|$)', parts.path):
            raise EditorialError('Use canonical /en or /ar URLs without query strings or fragments.')
        page = page_for_path(parts.path)
        if page is None:
            raise EditorialError('Every URL must be a registered published CMS page.')
        config = page_config(page)
        reason, canonical = sitemap_eligibility(page, config, page_path(page), redirects)
        locale = parts.path.split('/')[1]
        if reason != 'included' or url.rstrip('/') != localized_storefront_url(canonical, locale).rstrip('/'):
            raise EditorialError('Excluded, noindex, draft, redirected and non-canonical URLs cannot be submitted.')
        if locale == 'ar' and not PageLocaleRelease.objects.filter(page=page, locale='ar', status__in=['published','stale']).exists():
            raise EditorialError('Publish the Arabic version before submitting its URL.')
        if url not in result:
            result.append(url)
    return result


@transaction.atomic
def enqueue(urls, actor):
    authorise(actor)
    if not configured():
        raise EditorialError('Configure INDEXNOW_KEY on the backend and deploy the storefront key-file route first.')
    urls = eligible_urls(urls)
    lock, _ = CMSWorkerRun.objects.get_or_create(name='indexnow-queue')
    CMSWorkerRun.objects.select_for_update().get(pk=lock.pk)
    if IndexNowSubmission.objects.filter(state__in=['queued','processing']).exists():
        raise EditorialError('An IndexNow batch is already pending. Wait for the editorial worker.')
    return IndexNowSubmission.objects.create(urls=urls, actor_id=str(actor.pk))


def run_submissions(limit=1):
    # Never silently resend an interrupted request whose receipt is unknown.
    IndexNowSubmission.objects.filter(state='processing', updated_at__lt=timezone.now()-timedelta(minutes=10)).update(state='unknown', result='Worker interrupted. Receipt is unknown; review before resubmitting.')
    count = 0
    for pk in list(IndexNowSubmission.objects.filter(state='queued').values_list('pk', flat=True)[:min(limit, 2)]):
        with transaction.atomic():
            row = IndexNowSubmission.objects.select_for_update().get(pk=pk)
            if row.state != 'queued':
                continue
            row.state = 'processing'; row.save(update_fields=['state','updated_at'])
        try:
            if not configured():
                raise EditorialError('IndexNow is not configured.')
            urls = eligible_urls(row.urls)  # Recheck publication/exclusions at delivery time.
            origin = settings.FRONTEND_URL.rstrip('/')
            from cms.seo_operations import fetch_public_html
            status, _, key_body = fetch_public_html(origin+'/indexnow-key.txt')
            if status != 200 or key_body != settings.INDEXNOW_KEY:
                raise EditorialError('The storefront ownership file is missing or does not match the configured key.')
            response = requests.post('https://api.indexnow.org/indexnow', json={
                'host': urlsplit(origin).netloc, 'key': settings.INDEXNOW_KEY,
                'keyLocation': origin+'/indexnow-key.txt', 'urlList': urls},
                timeout=(3, 15), allow_redirects=False)
            row.state = 'accepted' if response.status_code == 200 else 'pending_verification' if response.status_code == 202 else 'failed'
            row.result = f'HTTP {response.status_code}. Receipt is not a guarantee of crawling or indexing.'
        except EditorialError as exc:
            row.state = 'blocked'; row.result = str(exc)
        except (requests.RequestException, OSError):
            row.state = 'unknown'; row.result = 'Network failure; receipt is unknown. Review before resubmitting.'
        row.processed_at = timezone.now()
        row.save(update_fields=['state','result','processed_at','updated_at'])
        count += 1
    return {'processed': count}
