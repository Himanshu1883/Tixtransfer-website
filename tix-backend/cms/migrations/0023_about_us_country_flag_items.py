from django.db import migrations


COUNTRIES = (
    ('United Kingdom', '🇬🇧'),
    ('United States', '🇺🇸'),
    ('France', '🇫🇷'),
    ('Germany', '🇩🇪'),
    ('Italy', '🇮🇹'),
    ('Spain', '🇪🇸'),
    ('Mexico', '🇲🇽'),
    ('Saudi Arabia', '🇸🇦'),
    ('United Arab Emirates', '🇦🇪'),
    ('India', '🇮🇳'),
    ('Cyprus', '🇨🇾'),
)


def add_country_items(apps, schema_editor):
    PageSection = apps.get_model('cms', 'PageSection')
    SectionItem = apps.get_model('cms', 'SectionItem')
    db = schema_editor.connection.alias
    section = PageSection.objects.using(db).filter(
        page__slug='about-us', key='our-presence-across-the-globe'
    ).first()
    if section is None:
        return

    section.body = (
        'We support customers and partners across multiple regions through distributed teams and trusted suppliers.\n\nAnd beyond.'
    )
    extra = dict(section.extra or {})
    extra['layout'] = 'country_flags'
    section.extra = extra
    section.save(update_fields=['body', 'extra'])

    for index, (name, flag) in enumerate(COUNTRIES, start=1):
        slug = 'country-' + name.lower().replace(' ', '-')
        SectionItem.objects.using(db).update_or_create(
            section=section, slug=slug,
            defaults={'title': name, 'body': '', 'badge': flag, 'href': '', 'sort_order': index * 10, 'is_visible': True, 'extra': {}},
        )

    from django.core.cache import cache

    version_key = 'cms:public:version:v1'
    try:
        cache.incr(version_key)
    except ValueError:
        cache.set(version_key, 2, None)


class Migration(migrations.Migration):
    dependencies = [('cms', '0022_company_contact_tracking_content')]
    operations = [migrations.RunPython(add_country_items, migrations.RunPython.noop)]
