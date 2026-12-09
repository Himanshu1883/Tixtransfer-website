"""Currencies and exchange rates (api.models.Currency).

SeatsBrokers prices each event in its own currency and can't convert, so card prices are
converted here (rates are units per 1 GBP). Live rates come from open.er-api.com (free, no key,
daily, includes AED); a currency with ``auto_update`` off keeps the admin's rate.
"""
import json
import logging
import threading
import urllib.request
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.core.cache import cache
from django.utils import timezone

from api.models import Currency

logger = logging.getLogger(__name__)

LIVE_RATES_URL = 'https://open.er-api.com/v6/latest/GBP'
LIVE_SOURCE = 'open.er-api.com'
STALE_AFTER = timedelta(hours=24)
PUBLIC_CACHE_KEY = 'currencies:public:v1'
PUBLIC_CACHE_SECONDS = 300


class RatesUnavailable(Exception):
    pass


def fetch_live_rates(timeout=10):
    """{code: units per 1 GBP} from the live source."""
    try:
        with urllib.request.urlopen(urllib.request.Request(LIVE_RATES_URL, headers={'Accept': 'application/json'}),
                                    timeout=timeout) as response:
            payload = json.loads(response.read().decode('utf-8'))
    except (OSError, ValueError) as exc:
        raise RatesUnavailable(f'Live rates could not be loaded: {exc}') from exc
    rates = payload.get('rates') if isinstance(payload, dict) else None
    if payload.get('result') != 'success' or not isinstance(rates, dict):
        raise RatesUnavailable('Live rates response was not usable.')
    return rates


def update_rates(rates=None):
    """Apply live rates to every currency with auto_update on. Returns the codes updated."""
    rates = rates if rates is not None else fetch_live_rates()
    now = timezone.now()
    updated = []
    for currency in Currency.objects.filter(auto_update=True).exclude(code=Currency.BASE):
        try:
            value = Decimal(str(rates.get(currency.code)))
        except (InvalidOperation, TypeError, ValueError):
            continue
        if not value.is_finite() or value <= 0:
            continue
        currency.rate = value.quantize(Decimal('0.000001'))
        currency.rate_source = LIVE_SOURCE
        currency.rate_updated_at = now
        currency.save(update_fields=['rate', 'rate_source', 'rate_updated_at', 'updated_at'])
        updated.append(currency.code)
    clear_public_cache()
    return updated


def clear_public_cache():
    cache.delete(PUBLIC_CACHE_KEY)


def rates_are_stale():
    """A currency set to auto-update has never been updated, or not for a day."""
    auto = Currency.objects.filter(auto_update=True, is_enabled=True).exclude(code=Currency.BASE)
    if not auto.exists():
        return False
    if auto.filter(rate_updated_at__isnull=True).exists():
        return True
    oldest = auto.order_by('rate_updated_at').values_list('rate_updated_at', flat=True).first()
    return timezone.now() - oldest > STALE_AFTER


def refresh_if_stale():
    """Start a background update when rates are over a day old (one at a time, never blocking)."""
    if not rates_are_stale() or not cache.add('currencies:refreshing', True, 600):
        return

    def run():
        from django.db import connections
        try:
            update_rates()
        except RatesUnavailable as exc:
            logger.warning('%s', exc)
        finally:
            connections.close_all()

    threading.Thread(target=run, name='currency-rates', daemon=True).start()


def public_currencies():
    """The storefront's currency menu: enabled currencies that have a rate (base first)."""
    cached = cache.get(PUBLIC_CACHE_KEY)
    if cached is not None:
        return cached
    currencies = []
    default = None
    for currency in Currency.objects.filter(is_enabled=True):
        rate = currency.effective_rate()
        if rate is None:
            continue
        currencies.append({'code': currency.code, 'name': currency.name, 'symbol': currency.symbol,
                           'rate': str(rate.quantize(Decimal('0.000001'))),
                           'updated_at': currency.rate_updated_at.isoformat() if currency.rate_updated_at else None})
        if currency.is_default:
            default = currency.code
    data = {'base': Currency.BASE, 'default': default or Currency.BASE, 'currencies': currencies}
    cache.set(PUBLIC_CACHE_KEY, data, PUBLIC_CACHE_SECONDS)
    return data


def convert(amount, from_code, to_code):
    """`amount` in `from_code` as `to_code` (via GBP); None when a rate is missing."""
    amount = Decimal(str(amount))
    if (from_code or '').upper() == (to_code or '').upper():
        return amount
    rates = {row.code: row.effective_rate() for row in Currency.objects.filter(code__in=[from_code.upper(), to_code.upper()])}
    source, target = rates.get(from_code.upper()), rates.get(to_code.upper())
    if not source or not target:
        return None
    return amount / source * target
