from django.db import models


class PageSnapshot(models.Model):
    """A durable public projection and its coalesced rebuild request."""
    key = models.CharField(max_length=160, primary_key=True)
    requested_revision = models.PositiveBigIntegerField(default=1)
    built_revision = models.PositiveBigIntegerField(default=0)
    body = models.BinaryField(default=bytes)
    digest = models.CharField(max_length=64, blank=True)
    built_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=120, blank=True)


class GuideEntry(models.Model):
    """Rebuildable routing index; canonical catalog models remain the source of truth."""
    path = models.CharField(max_length=300, primary_key=True)
    kind = models.CharField(max_length=20, db_index=True)
    source_id = models.CharField(max_length=255)
    name = models.CharField(max_length=255, db_index=True)
    detail = models.CharField(max_length=255, blank=True)
    image = models.CharField(max_length=1024, blank=True)


class CacheInvalidation(models.Model):
    """Coalesced durable delivery; failed webhooks remain pending across restarts."""
    tag = models.CharField(max_length=40, primary_key=True)
    token = models.CharField(max_length=32)
    delivered_token = models.CharField(max_length=32, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=80, blank=True)
