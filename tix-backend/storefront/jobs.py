"""Database outbox: repeated writes coalesce into two bounded projections."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import logging
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import F
from django.db.models.signals import post_save, post_delete
from django.utils import timezone
from .models import PageSnapshot

KEYS = ('en/layout', 'en/home')


_deferred = ContextVar('storefront_deferred_rebuild', default=None)


@contextmanager
def defer_rebuilds():
    if _deferred.get() is not None:
        yield
        return
    pending = {'dirty': False}
    token = _deferred.set(pending)
    try:
        yield
    finally:
        _deferred.reset(token)
        if pending['dirty']:
            request_rebuild()


def request_rebuild(**kwargs):
    pending = _deferred.get()
    if pending is not None:
        pending['dirty'] = True
        return
    from .invalidation import enqueue_invalidation
    enqueue_invalidation('discovery')
    for key in KEYS:
        row, created = PageSnapshot.objects.get_or_create(key=key)
        if not created:
            PageSnapshot.objects.filter(pk=key).update(requested_revision=F('requested_revision') + 1)


def install_receivers():
    from api.models import Category, Event, Performer, Tournament, Venue
    from cms.models import EventLifecycle, LocaleString, SitePage, PageSection, SectionItem
    for model in (Category, Event, Performer, Tournament, Venue, EventLifecycle, LocaleString, SitePage, PageSection, SectionItem):
        for signal, label in ((post_save, 'save'), (post_delete, 'delete')):
            signal.connect(request_rebuild, sender=model, weak=False,
                dispatch_uid=f'storefront.{model._meta.label_lower}.{label}')


def rebuild_pending():
    from .builders import build
    completed = 0
    for key in KEYS:
        # Short queue with row locks: concurrent workers cannot publish out of order.
        # Writers wait for the bounded build, then request a subsequent revision.
        with transaction.atomic():
            row = PageSnapshot.objects.select_for_update(skip_locked=True).filter(
                key=key, requested_revision__gt=F('built_revision')).first()
            if row is None:
                continue
            try:
                with transaction.atomic():
                    body = json.dumps({'data': build(key)}, cls=DjangoJSONEncoder,
                        ensure_ascii=False, separators=(',', ':')).encode()
                    if len(body) > 50_000:
                        raise ValueError('Storefront payload exceeds 50 KB budget')
            except Exception as exc:
                # Never persist exception text: upstream exceptions may contain secrets.
                row.error = type(exc).__name__
                row.save(update_fields=['error'])
                logging.getLogger(__name__).error('Storefront build failed: key=%s type=%s', key, row.error)
                continue
            changed = row.digest != hashlib.sha256(body).hexdigest()
            row.body = body
            row.digest = hashlib.sha256(body).hexdigest()
            row.built_revision = row.requested_revision
            row.built_at = timezone.now()
            row.error = ''
            row.save()
            from .invalidation import enqueue_invalidation
            if changed:
                enqueue_invalidation('snapshot:' + key.split('/')[1])
            if key == 'en/layout':
                enqueue_invalidation('discovery')
            completed += 1
    return completed
