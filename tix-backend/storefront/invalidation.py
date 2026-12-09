import hashlib
import hmac
import json
import time
import uuid
from datetime import timedelta
import requests
from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone
from .models import CacheInvalidation

TAGS = ('snapshot:layout', 'snapshot:home', 'discovery')


def enqueue_invalidation(*tags):
    for tag in tags:
        if tag not in TAGS:
            raise ValueError('Unsupported storefront cache tag')
        CacheInvalidation.objects.update_or_create(tag=tag, defaults={
            'token': uuid.uuid4().hex, 'attempts': 0, 'retry_at': None, 'error': ''})


def deliver_pending():
    url = settings.STOREFRONT_REVALIDATE_URL
    secret = settings.STOREFRONT_REVALIDATE_SECRET
    if not url or not secret:
        return 0
    delivered = 0
    rows = CacheInvalidation.objects.exclude(token=F('delivered_token')).filter(
        Q(retry_at__isnull=True) | Q(retry_at__lte=timezone.now()))
    for row in rows:
        body = json.dumps({'version': 1, 'id': row.token, 'tags': [row.tag]}, separators=(',', ':')).encode()
        timestamp = str(int(time.time()))
        signature = hmac.new(secret.encode(), timestamp.encode() + b'.' + body, hashlib.sha256).hexdigest()
        try:
            response = requests.post(url, data=body, headers={
                'Content-Type': 'application/json', 'X-Tix-Timestamp': timestamp,
                'X-Tix-Signature': signature, 'User-Agent': 'Tixtransfer-Worker/1.0'},
                timeout=(1, 3), allow_redirects=False)
            if response.status_code != 200:
                raise RuntimeError('Webhook rejected')
        except Exception as exc:
            CacheInvalidation.objects.filter(pk=row.pk, token=row.token).update(
                attempts=row.attempts + 1, error=type(exc).__name__,
                retry_at=timezone.now() + timedelta(seconds=min(60, 2 ** min(row.attempts + 1, 6))))
            continue
        # A newer queued token must not be marked delivered by this older request.
        delivered += CacheInvalidation.objects.filter(pk=row.pk, token=row.token).update(
            delivered_token=row.token, attempts=0, retry_at=None, error='')
    return delivered
