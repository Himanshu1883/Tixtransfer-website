from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from cms.locale import LOCALE_ARABIC
from cms.models import LocaleString
from cms.translation import (
    OBJECT_TYPE_CATALOG_NAME,
    TranslationRateLimited,
    batch_translate_catalog_names,
    check_translation_backend,
    translation_unavailable_reason,
)


class Command(BaseCommand):
    help = 'Translate unique catalog display names into cms_locale_strings (uses configured translation backend).'

    def add_arguments(self, parser):
        parser.add_argument('locale', nargs='?', default=LOCALE_ARABIC)
        parser.add_argument('--limit', type=int, default=0, help='Max names to process (0 = all)')
        parser.add_argument(
            '--batch-size',
            type=int,
            default=40,
            help='Strings per Google Translate batch request (default: 40)',
        )

    def handle(self, *args, **options):
        from api.models import Event, Performer, Tournament

        try:
            check_translation_backend()
        except RuntimeError as exc:
            raise CommandError(str(exc)) from exc

        locale = options['locale']
        names: set[str] = set()
        for qs in (
            Event.objects.values_list('team_name_a', flat=True),
            Event.objects.values_list('team_name_b', flat=True),
            Event.objects.values_list('tournament_name', flat=True),
            Event.objects.values_list('match_name', flat=True),
            Performer.objects.values_list('name', flat=True),
            Tournament.objects.values_list('tournament_name', flat=True),
        ):
            for value in qs:
                text = (value or '').strip()
                if text:
                    names.add(text)

        ordered = sorted(names, key=str.lower)
        limit = int(options['limit'] or 0)
        if limit:
            ordered = ordered[:limit]

        existing_ids = set(
            LocaleString.objects.filter(
                object_type=OBJECT_TYPE_CATALOG_NAME,
                field_name='label',
                locale=locale,
            )
            .exclude(value='')
            .values_list('object_id', flat=True)
        )
        pending: list[str] = []
        for name in ordered:
            object_id = slugify(name)
            if object_id and object_id not in existing_ids:
                pending.append(name)

        if not pending:
            self.stdout.write(
                self.style.SUCCESS(f'Translated 0 of {len(ordered)} unique name(s) for {locale} (nothing pending).')
            )
            return

        if translation_unavailable_reason():
            raise CommandError(translation_unavailable_reason())

        batch_size = max(1, int(options['batch_size'] or 40))
        try:
            translated_map = batch_translate_catalog_names(
                pending,
                locale,
                batch_size=batch_size,
            )
        except TranslationRateLimited as exc:
            raise CommandError(
                'Translation API rate limited after retries. Wait a few minutes and retry, '
                'use --limit for a smaller run, or set TRANSLATION_BACKEND=aws.'
            ) from exc

        rows: list[LocaleString] = []
        for english, translated in translated_map.items():
            object_id = slugify(english)
            if not object_id:
                continue
            rows.append(
                LocaleString(
                    object_type=OBJECT_TYPE_CATALOG_NAME,
                    object_id=object_id,
                    field_name='label',
                    locale=locale,
                    value=translated,
                )
            )
        updated = 0
        if rows:
            # MySQL cannot target a named conflict key; normal saves also retain
            # per-field audit history for the translation import.
            from django.db import transaction
            for start in range(0, len(rows), 250):
                with transaction.atomic():
                    for row in rows[start:start + 250]:
                        LocaleString.objects.update_or_create(
                            object_type=row.object_type, object_id=row.object_id,
                            field_name=row.field_name, locale=row.locale,
                            defaults={'value': row.value})
            updated = len(rows)

        self.stdout.write(
            self.style.SUCCESS(
                f'Translated {updated} of {len(ordered)} unique name(s) for {locale} '
                f'({len(pending)} pending, batch size {batch_size}).'
            )
        )


