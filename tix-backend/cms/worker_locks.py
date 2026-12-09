"""Database leases prevent overlapping scheduled workers across backend hosts."""
from contextvars import ContextVar
from datetime import timedelta
from functools import wraps
from uuid import uuid4
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone
from cms.models import CMSWorkerRun

active_lease = ContextVar('cms_worker_lease', default=None)


def renew_worker():
    lease = active_lease.get()
    if lease is None:
        return
    name, token, minutes = lease
    updated = CMSWorkerRun.objects.filter(pk=name, lease_token=token, lease_until__gt=timezone.now()).update(
        lease_until=timezone.now() + timedelta(minutes=minutes))
    if not updated:
        raise CommandError('Worker lease expired or changed. Stop and retry after checking worker status.')


def exclusive_worker(name, minutes=15):
    def decorator(handler):
        @wraps(handler)
        def run(*args, **kwargs):
            token = uuid4().hex
            with transaction.atomic():
                CMSWorkerRun.objects.get_or_create(pk=name)
                worker = CMSWorkerRun.objects.select_for_update().get(pk=name)
                if worker.lease_token and worker.lease_until and worker.lease_until > timezone.now():
                    raise CommandError(f'The {name} worker is already running. No work was started.')
                worker.lease_token = token
                worker.lease_until = timezone.now() + timedelta(minutes=minutes)
                worker.save(update_fields=['lease_token', 'lease_until'])
            context = active_lease.set((name, token, minutes))
            try:
                return handler(*args, **kwargs)
            finally:
                active_lease.reset(context)
                # An expired process cannot release another worker's lease.
                CMSWorkerRun.objects.filter(pk=name, lease_token=token).update(lease_token='', lease_until=None)
        return run
    return decorator
