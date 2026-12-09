"""Point the primary nav's More Tickets item at the hub (/categories/more) instead of /tickets,
which has no storefront page. Rows an admin already changed are left alone."""
from django.db import migrations

OLD = '/tickets'
NEW = '/categories/more'


def forwards(apps, schema_editor):
    NavItem = apps.get_model('cms', 'NavItem')
    for item in NavItem.objects.filter(parent__isnull=True, label__iexact='More Tickets'):
        extra = dict(item.extra or {})
        changed = []
        if extra.get('href_prefix') == OLD:
            extra['href_prefix'] = NEW
            item.extra = extra
            changed.append('extra')
        if item.href == OLD:
            item.href = NEW
            changed.append('href')
        if changed:
            item.save(update_fields=changed)


def backwards(apps, schema_editor):
    NavItem = apps.get_model('cms', 'NavItem')
    for item in NavItem.objects.filter(parent__isnull=True, label__iexact='More Tickets'):
        extra = dict(item.extra or {})
        changed = []
        if extra.get('href_prefix') == NEW:
            extra['href_prefix'] = OLD
            item.extra = extra
            changed.append('extra')
        if item.href == NEW:
            item.href = OLD
            changed.append('href')
        if changed:
            item.save(update_fields=changed)


class Migration(migrations.Migration):
    dependencies = [('cms', '0029_blogpost_author_bio')]

    operations = [migrations.RunPython(forwards, backwards)]
