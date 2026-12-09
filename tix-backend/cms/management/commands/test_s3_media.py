"""Verify S3 credentials and PutObject for CMS media."""

from __future__ import annotations

import io

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from cms.storage import cms_media_storage


class Command(BaseCommand):
    help = 'Upload a tiny test object to S3 using the same storage as CMS media. Deletes it after check.'

    def handle(self, *args, **options):
        if not getattr(settings, 'USE_S3_CMS_MEDIA', False):
            raise CommandError('USE_S3_CMS_MEDIA is false — set AWS_* in .env first.')

        storage = cms_media_storage()
        key = 'cms/_django_s3_probe.txt'
        body = b'1boxoffice cms media probe'
        self.stdout.write(f'Bucket: {settings.AWS_STORAGE_BUCKET_NAME}')
        self.stdout.write(f'Prefix: {settings.AWS_BUCKET_FOLDER}')
        self.stdout.write(f'Storage: {type(storage).__name__}')

        try:
            saved = storage.save(key, ContentFile(body))
            self.stdout.write(self.style.SUCCESS(f'PutObject OK: {saved}'))
            url = storage.url(saved)
            self.stdout.write(f'URL: {url}')
            storage.delete(saved)
            self.stdout.write(self.style.SUCCESS('Delete probe object OK'))
        except Exception as exc:
            raise CommandError(
                f'S3 upload failed: {exc}\n'
                'Common fixes:\n'
                '  • IAM: s3:PutObject, s3:GetObject, s3:DeleteObject on '
                f'arn:aws:s3:::{settings.AWS_STORAGE_BUCKET_NAME}/{settings.AWS_BUCKET_FOLDER}/*\n'
                '  • Do not set public-read ACL (bucket owner enforced).\n'
                '  • Bucket policy: allow public s3:GetObject on this prefix if the storefront needs direct URLs.'
            ) from exc
