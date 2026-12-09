"""Configure reference hero category badges and the editable trust strip."""
from django.db import migrations

CATEGORIES = [
    ('Football', ('Football',), '#5F4B8B'),
    ('Formula 1', ('Formula 1', 'Formula One'), '#BC243C'),
    ('Concerts', ('Concerts', 'Concert'), '#BB2649'),
    ('Festivals', ('Festivals', 'Festival'), '#E15D44'),
    ('Rugby', ('Rugby',), '#45B8AC'),
    ('Tennis', ('Tennis',), '#88B04B'),
    ('Comedy', ('Comedy', 'Stand Up Comedy'), '#B565A7'),
]
TRUST = [
    ('150% Money Back Guarantee', '150% Money Back Guarantee!'),
    ('Trusted by Fans Since 2006', 'Trusted by Football Fans Since 2006'),
    ('Verified Tickets From Trusted Sellers', 'Verified Tickets From Trusted Sellers'),
    ('24/7 Customer Service', '24/7 Customer service all the way to your seat'),
]


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    Item = apps.get_model('cms', 'SectionItem')
    Category = apps.get_model('api', 'Category')
    alias = schema_editor.connection.alias
    cards = []
    for title, aliases, color in CATEGORIES:
        row = Category.objects.using(alias).filter(name__in=aliases).first()
        cards.append({'title': title, 'query': row.name if row else title, 'category_id': str(row.pk) if row else '', 'color': color})
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        hero = Section.objects.using(alias).filter(page_id=page.pk, key='hero').first()
        if hero:
            hero.extra = {**(hero.extra or {}), 'chip_source': 'categories', 'show_search': False, 'category_cards': cards}
            hero.save(using=alias, update_fields=['extra'])
        strip, _ = Section.objects.using(alias).get_or_create(page_id=page.pk, key='trust-strip', defaults={'heading': 'Why Fans Trust 1BoxOffice', 'extra': {'source': 'cms'}})
        strip.is_visible = True
        strip.save(using=alias, update_fields=['is_visible'])
        for index, (old, title) in enumerate(TRUST):
            item, created = Item.objects.using(alias).get_or_create(section_id=strip.pk, slug=f'trust-{index}', defaults={'title': title, 'sort_order': index})
            if not created and item.title.casefold() == old.casefold():
                item.title = title
                item.save(using=alias, update_fields=['title'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0067_homepage_league_panel_presentation')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
