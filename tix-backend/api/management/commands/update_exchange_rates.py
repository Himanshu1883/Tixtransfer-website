"""Update storefront exchange rates from the live source (daily; also run after deploying).

    python manage.py update_exchange_rates
"""
from django.core.management.base import BaseCommand, CommandError

from api.services.currency import RatesUnavailable, update_rates


class Command(BaseCommand):
    help = 'Update currency exchange rates (per 1 GBP) from live rates, for currencies set to auto-update.'

    def handle(self, *args, **options):
        try:
            updated = update_rates()
        except RatesUnavailable as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f'Updated {len(updated)} currencies: {", ".join(updated) or "none"}.')
