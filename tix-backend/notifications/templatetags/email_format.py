"""Filters every email template can use without ``{% load %}`` (registered as a template builtin).

``{{ booking.total|money:booking.currency }}`` → ``£ 240.00`` — the symbol comes from Admin →
Currencies (api.Currency.symbol), with a fallback for common codes, followed by a space."""
from django import template
from django.core.cache import cache

register = template.Library()

FALLBACK_SYMBOLS = {'GBP': '£', 'EUR': '€', 'USD': '$', 'CHF': 'CHF', 'AUD': 'A$', 'CAD': 'C$', 'JPY': '¥',
                    'INR': '₹', 'SEK': 'kr', 'NOK': 'kr', 'DKK': 'kr', 'PLN': 'zł', 'AED': 'AED'}
CACHE_KEY = 'currencies:symbols:v1'


def _symbols() -> dict:
    symbols = cache.get(CACHE_KEY)
    if symbols is None:
        symbols = dict(FALLBACK_SYMBOLS)
        try:
            from api.models import Currency
            symbols.update({code.upper(): symbol for code, symbol in Currency.objects.values_list('code', 'symbol')
                            if symbol and symbol.strip()})
        except Exception:  # noqa: BLE001 — a missing table must never stop an email
            pass
        cache.set(CACHE_KEY, symbols, 300)
    return symbols


def currency_symbol(code) -> str:
    code = str(code or '').strip().upper()
    return _symbols().get(code, code) if code else ''


@register.filter
def money(amount, currency=''):
    if amount is None or amount == '':
        return ''
    symbol = currency_symbol(currency)
    if not symbol:
        return str(amount)
    return f'{symbol} {amount}'


@register.filter(name='currency_symbol')
def currency_symbol_filter(code):
    return currency_symbol(code)
