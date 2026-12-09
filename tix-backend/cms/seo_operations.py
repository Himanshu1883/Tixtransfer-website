"""Observable publishing jobs and bounded checks of the configured storefront."""
from hashlib import sha256
from html.parser import HTMLParser
import ipaddress
import socket
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from django.utils import timezone
import requests

from api.models import User
from cms.editorial import EditorialError, authorise, publish_revisions
from cms.models import EditorialRevision, SEOIssue
from cms.seo import page_config, canonical_url
from cms.seo_routes import page_path


@transaction.atomic
def report_issue(kind, page, evidence, severity='warning'):
    key = sha256(f'{kind}:{page.pk if page else "site"}'.encode()).hexdigest()
    issue, created = SEOIssue.objects.select_for_update().get_or_create(key=key,
        defaults={'page': page, 'kind': kind, 'severity': severity, 'last_seen': timezone.now(), 'evidence': evidence})
    if not created:
        issue.evidence = evidence
        issue.last_seen = timezone.now()
        issue.occurrences += 1
        if issue.state == 'resolved':
            issue.state = 'open'
        issue.save(update_fields=['evidence', 'last_seen', 'occurrences', 'state', 'updated_at'])
    return issue


def run_due_publications(limit=50):
    result = {'published': 0, 'blocked': 0}
    ids = list(EditorialRevision.objects.filter(status='scheduled', scheduled_at__lte=timezone.now())
               .order_by('scheduled_at').values_list('pk', flat=True)[:limit])
    for pk in ids:
        revision = EditorialRevision.objects.get(pk=pk)
        actor = User.objects.filter(pk=revision.validation.get('scheduled_by') or revision.actor_id).first()
        try:
            if actor is None:
                raise EditorialError('The scheduling account no longer exists.')
            publish_revisions([pk], actor, accept_warnings=bool(revision.validation.get('accepted_warnings')))
            result['published'] += 1
        except EditorialError as exc:
            EditorialRevision.objects.filter(pk=pk, status='scheduled').update(status='blocked')
            report_issue('scheduled_publication_failed', revision.page, {'revision': pk, 'error': str(exc)}, 'error')
            result['blocked'] += 1
    return result


class LiveHead(HTMLParser):
    def __init__(self):
        super().__init__()
        self.language = ''
        self.direction = ''
        self.in_title = False
        self.title = ''
        self.robots = []
        self.canonical = []
        self.alternates = {}
        self.text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'html':
            self.language = attrs.get('lang', '')
            self.direction = attrs.get('dir', '')
        if tag == 'title':
            self.in_title = True
        if tag == 'meta' and attrs.get('name', '').lower() in ('robots', 'googlebot'):
            self.robots.append(attrs.get('content', '').lower())
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.canonical.append(attrs.get('href', ''))
        if tag == 'link' and attrs.get('rel') == 'alternate':
            self.alternates[attrs.get('hreflang', '')] = attrs.get('href', '')

    def handle_endtag(self, tag):
        if tag == 'title':
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        self.text.append(data)


def fetch_public_html(url):
    parsed = urlsplit(url)
    configured = urlsplit(getattr(settings, 'FRONTEND_URL', ''))
    if parsed.scheme not in ('http', 'https') or parsed.netloc != configured.netloc or parsed.username or parsed.password:
        raise EditorialError('Verification is restricted to the configured storefront.')
    # No redirects and no private destinations: CMS editors cannot use the checker
    # to fetch infrastructure endpoints. Credentials are never forwarded.
    for answer in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == 'https' else 80)):
        if not ipaddress.ip_address(answer[4][0]).is_global:
            raise EditorialError('Live verification requires a public storefront address.')
    with requests.get(url, timeout=(3, 10), allow_redirects=False, stream=True,
                      headers={'User-Agent': '1BoxOffice-SEO-Verification/1.0'}) as response:
        body = bytearray()
        for chunk in response.iter_content(65536):
            body.extend(chunk)
            if len(body) > 2 * 1024 * 1024:
                raise EditorialError('Verification response exceeded 2 MB.')
        return response.status_code, dict(response.headers), body.decode(response.encoding or 'utf-8', errors='replace')


def verify_revision(revision_id, actor, fetch=fetch_public_html):
    authorise(actor)
    revision = EditorialRevision.objects.select_related('page').get(pk=revision_id)
    if revision.status not in ('published', 'verified'):
        raise EditorialError('Publish the revision before checking its live delivery.')
    page = revision.page
    path = page_path(page)
    if not path:
        raise EditorialError('This CMS component does not have a standalone storefront route.')
    url = str(getattr(settings, 'FRONTEND_URL', '')).rstrip('/') + '/' + revision.locale + (path if path != '/' else '')
    expected = page_config(page)
    from cms.i18n import localize_page_payload
    from cms.seo import build_page_seo
    localized=localize_page_payload({'id':page.pk,'title':page.title,'extra':page.extra,'sections':[],
        'seo':{'title':page.seo_title or page.title,'description':page.seo_description,'image_url':page.seo_image_url}},revision.locale)
    expected_seo=build_page_seo(page,localized)
    failures = []
    status = None
    module_result = None
    metadata_failures = []
    try:
        status, headers, html = fetch(url)
        head = LiveHead(); head.feed(html)
        if status != 200:
            failures.append(f'Expected HTTP 200, received {status}.')
        if head.title.strip() != expected_seo['title'].strip():
            failures.append('Live title does not match current CMS content.')
        if head.canonical != [expected_seo['canonical_url']]:
            failures.append('Live canonical is missing, duplicated or different.')
        robots = ','.join(head.robots + [next((v for k, v in headers.items() if k.lower() == 'x-robots-tag'), '').lower()])
        if expected_seo['robots'].split(',')[0]=='index' and ('noindex' in robots or 'none' in robots.split(',')):
            failures.append('An indexable page is blocked by live robots directives.')
        if expected_seo['robots'].split(',')[0]=='noindex' and 'noindex' not in robots:
            failures.append('The intended noindex directive is missing.')
        if head.language.split('-')[0] != revision.locale:
            failures.append('Live HTML language does not match the revision.')
        if revision.locale == 'ar' and head.direction != 'rtl':
            failures.append('Arabic HTML is missing RTL direction.')
        for alternate in expected_seo.get('link_tags', []):
            if alternate.get('rel')!='alternate':continue
            if head.alternates.get(alternate['hreflang']) != alternate['href']:
                failures.append('Live language alternates do not match the configured URLs.')
        approved_languages={row['hreflang'] for row in expected_seo.get('link_tags',[]) if row.get('rel')=='alternate'}
        if set(head.alternates)-approved_languages:failures.append('Live page advertises an unpublished or unconfigured language equivalent.')
        metadata_failures=list(failures)
        if status == 200:
            from cms.module_verification import verify_modules
            module_result=verify_modules(page,revision.locale,html)
            failures.extend(module_result['failures'])
    except (requests.RequestException, OSError, EditorialError) as exc:
        failures.append(str(exc))
    result = {'revision': revision.pk, 'http_status': status, 'url': url, 'checked_at': timezone.now().isoformat(), 'scope': 'head_metadata_and_live_modules',
              'passed': not failures, 'failures': failures, 'modules':module_result,
              'rollback_safe':bool(status==200 and metadata_failures)}
    # A head-only check cannot certify a whole content revision. Keep publication
    # and delivery verification separate instead of claiming a false full pass.
    EditorialRevision.objects.filter(pk=revision.pk).update(verification=result)
    if metadata_failures or (status != 200 and failures):
        report_issue('live_metadata_mismatch', page, result, 'error')
    else:
        SEOIssue.objects.filter(page=page, kind='live_metadata_mismatch').update(state='resolved')
    if module_result and not module_result['passed']:
        report_issue('live_module_mismatch',page,result,'error')
    elif module_result:
        SEOIssue.objects.filter(page=page,kind='live_module_mismatch').update(state='resolved')
    return result


@transaction.atomic
def assign_issue(issue_id, actor, owner_id, due_at=None):
    authorise(actor)
    owner = User.objects.filter(pk=owner_id, is_active=True,
                               role__in=[User.ROLE_ADMIN, User.ROLE_MARKETING]).first()
    if owner is None:
        raise EditorialError('Choose an active Admin or Marketing owner.')
    if due_at is not None and timezone.is_naive(due_at):
        raise EditorialError('Due date needs an explicit timezone.')
    issue = SEOIssue.objects.select_for_update().get(pk=issue_id)
    before = {'owner_id': issue.owner_id, 'due_at': issue.due_at.isoformat() if issue.due_at else None}
    issue.owner_id = str(owner.pk)
    issue.due_at = due_at
    if issue.state == 'open':
        issue.state = 'in_progress'
    issue.save(update_fields=['owner_id', 'due_at', 'state', 'updated_at'])
    from cms.models import SEOChange
    if issue.page_id:
        SEOChange.objects.create(page_id=issue.page_id, actor_id=str(actor.pk), source='issue-assignment',
            before_revision='', after_revision='', changes=[{'field': f'issue:{issue.pk}', 'before': before,
            'after': {'owner_id': issue.owner_id, 'due_at': due_at.isoformat() if due_at else None}}])
    return issue


def recheck_issue(issue_id, actor):
    authorise(actor)
    issue = SEOIssue.objects.get(pk=issue_id)
    if issue.kind in ('live_metadata_mismatch','live_module_mismatch') and issue.evidence.get('revision'):
        return verify_revision(issue.evidence['revision'], actor)
    if issue.kind in ('live_metadata_mismatch','live_module_mismatch') and issue.page_id:
        revision = EditorialRevision.objects.filter(page_id=issue.page_id, status='published').first()
        if revision:
            return verify_revision(revision.pk, actor)
    if issue.kind=='arabic_link_missing' and issue.page_id:
        from cms.models import LocaleString
        from cms.translation_review import source_fields
        from cms.internal_links import localize_editorial_links,published_targets
        _,fields=source_fields(issue.page);targets=published_targets('ar');findings=[]
        for field in fields:
            value=LocaleString.objects.filter(object_type=field['object_type'],object_id=field['object_id'],field_name=field['field'],locale='ar').values_list('value',flat=True).first()
            if value and '<a' in value.lower():findings.extend(localize_editorial_links(value,'ar',targets)[1])
        if not findings:
            issue.state='resolved';issue.save(update_fields=['state','updated_at'])
        return {'passed':not findings,'scope':'arabic_editorial_links','evidence':findings}
    if issue.kind=='internal_link_review' and issue.page_id:
        from cms.internal_links import scan_page_links
        findings=scan_page_links(issue.page)
        return {'passed':not findings,'scope':'registered_internal_links','evidence':findings}
    from cms.content_health import HEALTH_KINDS,scan_content
    if issue.kind in HEALTH_KINDS and issue.page_id:
        scan_content(limit=1,after=issue.page_id-1)
        issue.refresh_from_db()
        return {'passed':issue.state=='resolved','scope':'content_health','evidence':issue.evidence}
    raise EditorialError('This issue requires its originating checker; it cannot be closed without verification.')


def verify_and_restore_revision(revision_id, actor, fetch=fetch_public_html):
    """Opt-in metadata rollback. Never restore on an outage or over a newer edit."""
    authorise(actor)
    revision = EditorialRevision.objects.get(pk=revision_id)
    if revision.status != 'published':
        raise EditorialError('Choose a currently published revision.')
    result = verify_revision(revision_id, actor, fetch=fetch)
    if result['passed']:
        return {**result, 'restoration': 'not_needed'}
    if result.get('http_status') != 200 or not result.get('rollback_safe',False):
        return {**result, 'restoration': 'not_attempted', 'reason': 'A response failure is not evidence of incorrect published content.'}
    from cms.editorial import restore_revision
    try:
        restored = restore_revision(revision_id, actor)
    except EditorialError as exc:
        return {**result, 'restoration':'blocked', 'reason':str(exc)}
    return {**result,'restoration':'published','restored_revision':restored.pk,
            'reason':'Previous fields restored in CMS. Verify restored storefront delivery separately.'}
