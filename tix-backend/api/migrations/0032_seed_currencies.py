from django.db import migrations

# The storefront's currencies: GBP is the base (rate 1). The others get their rates from the first
# `update_exchange_rates` run (or the admin); without a rate they aren't offered on the site.
CURRENCIES = (
    ('GBP', 'British Pound', '£', 1),
    ('EUR', 'Euro', '€', 2),
    ('USD', 'US Dollar', '$', 3),
    ('AED', 'UAE Dirham', 'AED', 4),
)


def seed(apps, schema_editor):
    Currency = apps.get_model('api', 'Currency')
    for code, name, symbol, order in CURRENCIES:
        Currency.objects.get_or_create(code=code, defaults={
            'name': name, 'symbol': symbol, 'sort_order': order,
            'rate': 1 if code == 'GBP' else None, 'is_default': code == 'GBP',
            'auto_update': code != 'GBP', 'rate_source': 'base' if code == 'GBP' else '',
        })


class Migration(migrations.Migration):
    dependencies = [('api', '0031_currencies')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
