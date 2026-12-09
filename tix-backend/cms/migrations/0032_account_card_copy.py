from django.db import migrations


def copy(apps, schema_editor):
    Section = apps.get_model('cms', 'PageSection')
    section = Section.objects.filter(page__slug='my-account', key='payment-methods').first()
    if not section:
        return
    extra = dict(section.extra or {})
    defaults = {'empty_message': 'No cards linked yet.', 'add_label': 'Add New Payment Method',
                'modal_heading': 'Add a new card', 'card_label': 'Card details', 'save_label': 'Add Card',
                'remove_label': 'Remove', 'default_label': 'Set as default',
                'consent_label': 'Save this card for future purchases.',
                'unavailable_message': 'Payment methods are temporarily unavailable.'}
    for key, value in defaults.items():
        extra.setdefault(key, value)
    section.extra = extra
    if section.body == 'Saved payment methods are not available yet.':
        section.body = 'Manage your saved payment methods.'
    section.save(update_fields=['extra', 'body'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0031_my_account_page')]
    operations = [migrations.RunPython(copy, migrations.RunPython.noop)]
