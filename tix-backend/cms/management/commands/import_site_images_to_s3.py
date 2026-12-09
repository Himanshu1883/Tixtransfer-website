from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from cms.media_assets import SITE_IMAGE_EXTENSIONS, import_site_image_file

SKIP_NAMES = frozenset({'manifest.json', 'INDEX.md', '.DS_Store'})


class Command(BaseCommand):
    help = (
        'Upload files from site_images/ to S3 (or local media) and create cms_media_assets rows. '
        'Each file is keyed by library_path so /images/<path> and CMS rewrite resolve to the S3 URL.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--root',
            type=str,
            default='',
            help='Override SITE_IMAGES_ROOT (default: settings.SITE_IMAGES_ROOT).',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Re-upload and update rows that already exist for a library_path.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='List files that would be imported without uploading.',
        )
        parser.add_argument(
            '--limit',
            type=int,
            default=0,
            help='Max files to import (0 = all).',
        )

    def handle(self, *args, **options):
        if not getattr(settings, 'USE_S3_CMS_MEDIA', False):
            self.stdout.write(
                self.style.WARNING(
                    'USE_S3_CMS_MEDIA is false — files will go to local MEDIA_ROOT. '
                    'Set AWS_* in .env and restart, then re-run this command for S3.'
                )
            )

        root = Path(options['root'] or settings.SITE_IMAGES_ROOT).resolve()
        if not root.is_dir():
            raise CommandError(f'site_images root not found: {root}')

        files: list[Path] = []
        for path in sorted(root.rglob('*')):
            if not path.is_file():
                continue
            if path.name in SKIP_NAMES:
                continue
            if path.suffix.lower() not in SITE_IMAGE_EXTENSIONS:
                continue
            files.append(path)

        limit = int(options['limit'] or 0)
        if limit > 0:
            files = files[:limit]

        self.stdout.write(f'Found {len(files)} image(s) under {root}')

        if options['dry_run']:
            for path in files[:20]:
                rel = path.relative_to(root).as_posix()
                self.stdout.write(f'  would import: {rel}')
            if len(files) > 20:
                self.stdout.write(f'  … and {len(files) - 20} more')
            return

        created = 0
        updated = 0
        skipped = 0
        force = bool(options['force'])

        for index, path in enumerate(files, start=1):
            rel = path.relative_to(root).as_posix()
            try:
                asset, was_created = import_site_image_file(path, rel, force=force)
            except Exception as exc:
                self.stderr.write(self.style.ERROR(f'{rel}: {exc}'))
                continue
            if was_created:
                created += 1
            elif force:
                updated += 1
            else:
                skipped += 1
            if index % 50 == 0 or index == len(files):
                self.stdout.write(f'  … {index}/{len(files)}')

        self.stdout.write(
            self.style.SUCCESS(
                f'Done. created={created} updated={updated} skipped={skipped} (total files={len(files)})'
            )
        )
