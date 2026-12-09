from django.core.management.base import BaseCommand

from cms.locale_import import import_locale_pack


class Command(BaseCommand):
    help = 'Import locale JSON packs into cms_locale_strings (bootstrap only; runtime reads the DB).'

    def add_arguments(self, parser):
        parser.add_argument('locale', nargs='?', default='ar', help='Locale code (default: ar)')

    def handle(self, *args, **options):
        locale = options['locale']
        counts = import_locale_pack(locale)
        for name, count in counts.items():
            self.stdout.write(f'{name}: updated {count} record(s)')
        self.stdout.write(self.style.SUCCESS(f'Locale import complete for {locale}.'))
