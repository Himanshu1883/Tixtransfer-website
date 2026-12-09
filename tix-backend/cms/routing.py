"""Exact, same-site route changes with loop, chain and private-route protection."""
from urllib.parse import unquote, urlsplit
import hashlib
import json
from django.db import transaction
from cms.editorial import EditorialError, authorise
from cms.models import SEORouteRule, SEOChange, SitePage
from cms.seo_routes import is_private_path, page_for_path
from cms.public_cache import bump_public_cache


def route_path(value):
    value = str(value or '').strip()
    parsed = urlsplit(value)
    decoded = unquote(parsed.path)
    if (not value.startswith('/') or value.startswith('//') or parsed.netloc or parsed.scheme or parsed.query
            or parsed.fragment or decoded.startswith('//') or '?' in decoded or '#' in decoded or '\\' in decoded or '..' in decoded.split('/')
            or any(ord(c) < 32 for c in decoded) or is_private_path(decoded)):
        raise EditorialError('Use a public same-site path without a query, fragment or private account route.')
    return value


@transaction.atomic
def save_route(actor, source, destination, status, reason, *, expected_revision=None):
    authorise(actor)
    source = route_path(source)
    if status not in (301, 302, 307, 308, 404, 410):
        raise EditorialError('Choose 301, 302, 307, 308, 404 or 410.')
    if not reason or not str(reason).strip():
        raise EditorialError('A routing reason is required.')
    destination = '' if status in (404, 410) else route_path(destination)
    # Serialise all rule edits, including insertion, using the stable homepage row.
    lock = SitePage.objects.select_for_update().order_by('pk').first()
    if lock is None:
        raise EditorialError('Create a CMS page before managing routes.')
    rules = {r.source_path: r for r in SEORouteRule.objects.select_for_update().filter(enabled=True)}
    if source == destination:
        raise EditorialError('A route cannot redirect to itself.')
    if destination in rules:
        raise EditorialError('The destination already redirects or returns 410. Choose its final live URL.')
    if any(rule.destination_path == source for rule in rules.values()):
        raise EditorialError('Other routes point here. Update those destinations in a reviewed batch before changing this route.')
    if destination and not page_for_path(destination):
        raise EditorialError('Register the destination in the SEO page directory before redirecting to it.')
    if destination and not page_for_path(destination).is_published:
        raise EditorialError('The redirect destination must be published.')
    existing = SEORouteRule.objects.filter(source_path=source).first()
    if expected_revision is not None and expected_revision != route_revision(existing):
        raise EditorialError('This rule changed. Reopen it and review the latest version before saving.')
    before = {'destination': existing.destination_path, 'status': existing.status_code} if existing else None
    rule, _ = SEORouteRule.objects.update_or_create(source_path=source, defaults={
        'destination_path': destination, 'status_code':status, 'reason':str(reason)[:500],
        'actor_id':str(actor.pk), 'enabled':True})
    SEOChange.objects.create(page_id=lock.pk, actor_id=str(actor.pk), before_revision='', after_revision='',
        source='routing', changes=[{'field':source, 'before':before,
            'after':{'destination':destination,'status':status,'reason':reason}}])
    transaction.on_commit(bump_public_cache)
    return rule


def route_revision(rule):
    if rule is None:
        return ''
    return hashlib.sha256(json.dumps([rule.pk, rule.source_path, rule.destination_path,
        rule.status_code, rule.enabled, rule.updated_at.isoformat()]).encode()).hexdigest()


@transaction.atomic
def disable_route(rule_id, actor, expected_revision, reason):
    authorise(actor)
    lock = SitePage.objects.select_for_update().order_by('pk').first()
    if lock is None:
        raise EditorialError('Create a CMS page before managing routes.')
    rule = SEORouteRule.objects.select_for_update().get(pk=rule_id)
    if not reason or not reason.strip():
        raise EditorialError('Enter a reason for disabling this rule.')
    if expected_revision != route_revision(rule):
        raise EditorialError('This rule changed. Reload it before disabling.')
    rule.enabled = False
    rule.save(update_fields=['enabled', 'updated_at'])
    SEOChange.objects.create(page_id=lock.pk, actor_id=str(actor.pk), source='routing',
        before_revision=expected_revision, after_revision=route_revision(rule),
        changes=[{'field': rule.source_path, 'before': {'enabled': True},
                  'after': {'enabled': False, 'reason': reason[:500]}}])
    transaction.on_commit(bump_public_cache)
    return rule
