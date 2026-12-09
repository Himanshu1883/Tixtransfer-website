"""Configure the dark live stats and expanded homepage marketplace article."""
from django.db import migrations

MORE_COPY = (
    "Every ticket on 1BoxOffice is sold by independent sellers on our resale marketplace. Prices may be above or below face value and are set by the seller. We handle every order end-to-end, with 24/7 customer support from purchase through to kick-off.",
    "From Arsenal and Manchester City in the Premier League to the UEFA Champions League Final and FIFA World Cup 2026, 1BoxOffice covers thousands of football matches across every major tournament worldwide. Browse upcoming fixtures, compare listings, and secure your seats today.",
)


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    Item = apps.get_model('cms', 'SectionItem')
    alias = schema_editor.connection.alias
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        stats = Section.objects.using(alias).filter(page_id=page.pk, key='stats').first()
        if stats:
            extra = dict(stats.extra or {})
            extra['show_ticket_total'] = False
            extra.setdefault('kicker', 'Trusted by fans since 2006')
            extra.setdefault('storefront_design', {'hero_base': '#08111f', 'hero_text': '#ffffff'})
            stats.extra = extra
            stats.save(using=alias, update_fields=['extra'])
        seo = Section.objects.using(alias).filter(page_id=page.pk, key='seo-content').first()
        if seo:
            if seo.body.startswith('1BoxOffice is a global ticket marketplace') and 'Every ticket on 1BoxOffice' not in seo.body:
                seo.body = seo.body.rstrip() + '\n\n' + '\n\n'.join(MORE_COPY)
                seo.save(using=alias, update_fields=['body'])
            if not Item.objects.using(alias).filter(section_id=seo.pk).exists():
                for index, (value, label) in enumerate([('150%', 'Money Back Guarantee'), ('24/7', 'Customer support'), ('2006', 'Trusted since')]):
                    Item.objects.using(alias).create(section_id=seo.pk, title=value, body=label, sort_order=index)
        market = Section.objects.using(alias).filter(page_id=page.pk, key='marketplace').first()
        if market:
            extra = dict(market.extra or {})
            extra.setdefault('points', ['Verified listings from trusted sellers', 'Secure checkout and protected payments', 'Support from checkout to kick-off'])
            market.extra = extra
            market.is_visible = True
            market.save(using=alias, update_fields=['extra', 'is_visible'])


class Migration(migrations.Migration):
    dependencies = [('cms', '0070_homepage_competition_tabs_and_brand_story')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
