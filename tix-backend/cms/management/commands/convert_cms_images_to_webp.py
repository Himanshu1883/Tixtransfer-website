"""Convert existing CMS images in S3 to WebP and point the database at the WebP copies.

New uploads are converted on save (cms/image_validation.py). This handles everything uploaded
before that: every image URL in our bucket that isn't WebP, wherever it is stored (any text, URL
or JSON field of the `cms` and `api` models), plus the media library's own files.

    python manage.py convert_cms_images_to_webp            # report only (dry run, the default)
    python manage.py convert_cms_images_to_webp --apply    # convert, upload, update the database
    python manage.py convert_cms_images_to_webp --revert webp-mapping-<time>.json   # undo the DB change

With --apply, for each image: the original is downloaded, converted (rotation applied, scaled to
2400 px max, quality 82) and uploaded beside it under the same key with a .webp extension. Originals
are never deleted or overwritten. Re-running is safe: an existing .webp copy is reused. The database
is updated without per-row save signals, then the public cache is bumped once (which also tells the
storefront to refresh). A mapping file (old URL -> new URL, plus every changed row) is written so
the database change can be reverted.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from urllib.parse import quote, unquote, urlsplit

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import models, transaction
from django.db.models.functions import Cast

RASTER_EXTENSIONS = ('jpg', 'jpeg', 'png', 'gif', 'bmp', 'tif', 'tiff', 'avif')
APP_LABELS = ('cms', 'api')


def _media_host() -> str:
    base = (getattr(settings, 'AWS_MEDIA_PUBLIC_BASE', '') or '').strip()
    host = urlsplit(base).netloc
    if not host:
        raise CommandError('AWS_MEDIA_PUBLIC_BASE / AWS_STORAGE_BUCKET_NAME is not configured.')
    return host


def _url_pattern(host: str) -> re.Pattern:
    ext = '|'.join(RASTER_EXTENSIONS)
    return re.compile(rf'https://{re.escape(host)}/[^\s"\'<>()\\]+?\.(?:{ext})(?:\?[^\s"\'<>()\\]*)?(?=$|[\s"\'<>()\\,])', re.I)


def _text_fields(model):
    for field in model._meta.concrete_fields:
        if isinstance(field, models.JSONField):
            yield field, True
        elif isinstance(field, (models.CharField, models.TextField)) and not isinstance(field, models.FileField):
            yield field, False


def _replace_in(value, mapping):
    """`value` with every old URL replaced (strings, lists, dicts); returns (new value, changed)."""
    if isinstance(value, str):
        new = value
        for old, replacement in mapping.items():
            if old in new:
                new = new.replace(old, replacement)
        return new, new != value
    if isinstance(value, list):
        out, changed = [], False
        for item in value:
            new, c = _replace_in(item, mapping)
            out.append(new)
            changed = changed or c
        return out, changed
    if isinstance(value, dict):
        out, changed = {}, False
        for key, item in value.items():
            new, c = _replace_in(item, mapping)
            out[key] = new
            changed = changed or c
        return out, changed
    return value, False


class Command(BaseCommand):
    help = 'Convert existing CMS images in S3 to WebP and update every database reference (dry run by default).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Convert, upload and update the database. Without it, only report.')
        parser.add_argument('--limit', type=int, default=0, help='Convert at most this many images (testing).')
        parser.add_argument('--revert', metavar='MAPPING_JSON', help='Undo the database change recorded in a mapping file.')

    # ---------------------------------------------------------------- scanning

    def _scan(self, pattern, host):
        """{url: [(model, pk, field_name, is_json)]} for every non-WebP image URL in the database."""
        found = defaultdict(list)
        for label in APP_LABELS:
            for model in apps.get_app_config(label).get_models():
                for field, is_json in _text_fields(model):
                    column = field.name
                    qs = model._default_manager.all()
                    if is_json:
                        qs = qs.annotate(_text=Cast(column, models.TextField())).filter(_text__icontains=host)
                    else:
                        qs = qs.filter(**{f'{column}__icontains': host})
                    for pk, value in qs.values_list('pk', column).iterator():
                        text = json.dumps(value) if is_json else (value or '')
                        if is_json:
                            text = text.replace('\\/', '/')
                        for url in set(pattern.findall(text)):
                            found[url].append((model, pk, column, is_json))
        return found

    def _media_assets(self):
        from cms.models import CmsMediaAsset
        rx = re.compile(rf'\.(?:{"|".join(RASTER_EXTENSIONS)})$', re.I)
        return [a for a in CmsMediaAsset.objects.exclude(file='') if rx.search(a.file.name or '')]

    # ---------------------------------------------------------------- S3

    def _s3(self):
        import boto3
        return boto3.client(
            's3',
            region_name=settings.AWS_S3_REGION_NAME or None,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID or None,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY or None,
        )

    def _convert_key(self, s3, bucket, key):
        """Upload a WebP copy of `key` (unless one exists); returns (new key, old bytes, new bytes)."""
        from io import BytesIO
        from PIL import Image
        from cms.image_validation import webp_bytes, webp_name
        new_key = webp_name(key)
        try:
            head = s3.head_object(Bucket=bucket, Key=new_key)
            return new_key, None, head.get('ContentLength')
        except s3.exceptions.ClientError:
            pass
        original = s3.get_object(Bucket=bucket, Key=key)['Body'].read()
        with Image.open(BytesIO(original)) as image:
            image.load()
            data = webp_bytes(image)
        s3.put_object(Bucket=bucket, Key=new_key, Body=data, ContentType='image/webp',
                      CacheControl='public, max-age=31536000, immutable')
        return new_key, len(original), len(data)

    # ---------------------------------------------------------------- run

    def handle(self, *args, **options):
        if options['revert']:
            return self._revert(options['revert'])
        host = _media_host()
        pattern = _url_pattern(host)
        bucket = settings.AWS_STORAGE_BUCKET_NAME
        found = self._scan(pattern, host)
        assets = self._media_assets()
        rows = {(m.__name__, pk, f) for refs in found.values() for m, pk, f, _ in refs}
        self.stdout.write(f'Images to convert: {len(found)} referenced URLs in {len(rows)} database fields, '
                          f'plus {len(assets)} media library files (bucket {bucket}, host {host}).')
        by_model = defaultdict(int)
        for refs in found.values():
            for model, _, field, _ in refs:
                by_model[f'{model.__name__}.{field}'] += 1
        for name, count in sorted(by_model.items(), key=lambda item: -item[1])[:25]:
            self.stdout.write(f'  {count:6}  {name}')
        if not options['apply']:
            self.stdout.write(self.style.WARNING('Dry run: nothing changed. Re-run with --apply to convert.'))
            return

        s3 = self._s3()
        limit = options['limit'] or None
        mapping, failed, before, after = {}, [], 0, 0
        for url in list(found)[:limit]:
            key = unquote(urlsplit(url).path.lstrip('/'))
            try:
                new_key, old_size, new_size = self._convert_key(s3, bucket, key)
            except Exception as exc:  # keep going; report at the end
                failed.append((url, str(exc)))
                continue
            query = urlsplit(url).query
            mapping[url] = f'https://{host}/{quote(new_key)}' + (f'?{query}' if query else '')
            before += old_size or 0
            after += new_size or 0
            self.stdout.write(f'  converted {key} -> {new_key}' + (f' ({(old_size or 0) // 1024} KB -> {(new_size or 0) // 1024} KB)' if old_size else ' (existing copy)'))

        changes = []
        with transaction.atomic():
            for url, replacement in mapping.items():
                for model, pk, column, _ in found[url]:
                    current = model._default_manager.filter(pk=pk).values_list(column, flat=True).first()
                    new_value, changed = _replace_in(current, {url: replacement})
                    if changed:
                        model._default_manager.filter(pk=pk).update(**{column: new_value})
                        changes.append({'model': model._meta.label, 'pk': str(pk), 'field': column})
            location = (getattr(settings, 'AWS_BUCKET_FOLDER', '') or '').strip('/')
            for asset in assets[:limit]:
                from cms.image_validation import webp_name
                name = asset.file.name
                key = f'{location}/{name}' if location else name
                try:
                    new_key, _, new_size = self._convert_key(s3, bucket, key)
                except Exception as exc:
                    failed.append((key, str(exc)))
                    continue
                type(asset)._default_manager.filter(pk=asset.pk).update(
                    file=webp_name(name), content_type='image/webp', byte_size=new_size or asset.byte_size)
                changes.append({'model': asset._meta.label, 'pk': str(asset.pk), 'field': 'file', 'old': name, 'new': webp_name(name)})

        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        mapping_file = f'webp-mapping-{stamp}.json'
        with open(mapping_file, 'w', encoding='utf-8') as handle:
            json.dump({'urls': mapping, 'changes': changes}, handle, indent=1)

        from cms.public_cache import bump_public_cache
        bump_public_cache()
        saved = (before - after) / 1048576 if before else 0
        self.stdout.write(self.style.SUCCESS(
            f'Converted {len(mapping)} URLs, updated {len(changes)} database fields; '
            f'{saved:.1f} MB smaller for the newly converted files. Mapping: {mapping_file}'))
        for url, error in failed[:20]:
            self.stdout.write(self.style.ERROR(f'  failed {url}: {error}'))
        if failed:
            self.stdout.write(self.style.ERROR(f'{len(failed)} images failed (left unchanged).'))

    def _revert(self, mapping_file):
        with open(mapping_file, encoding='utf-8') as handle:
            data = json.load(handle)
        reverse = {new: old for old, new in data['urls'].items()}
        reverted = 0
        with transaction.atomic():
            for change in data['changes']:
                model = apps.get_model(change['model'])
                if change['field'] == 'file' and 'old' in change:
                    model._default_manager.filter(pk=change['pk']).update(file=change['old'])
                    reverted += 1
                    continue
                current = model._default_manager.filter(pk=change['pk']).values_list(change['field'], flat=True).first()
                new_value, changed = _replace_in(current, reverse)
                if changed:
                    model._default_manager.filter(pk=change['pk']).update(**{change['field']: new_value})
                    reverted += 1
        from cms.public_cache import bump_public_cache
        bump_public_cache()
        self.stdout.write(self.style.SUCCESS(f'Reverted {reverted} database fields from {mapping_file}. The WebP copies stay in S3.'))
