"""Use the supplied lower homepage layout, retaining existing editable content."""
from django.db import migrations

ORDER = ['stats', 'trending-teams', 'hospitality', 'sell-tickets', 'how-to-buy', 'why-us', 'guides', 'seo-content', 'faq']


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    alias = schema_editor.connection.alias
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        page.extra = {**(page.extra or {}), 'lower_section_order': ORDER}
        page.save(using=alias, update_fields=['extra'])
        for section in Section.objects.using(alias).filter(page_id=page.pk, key__in=ORDER + ['newsletter']):
            fields = ['is_visible']
            section.is_visible = True
            if section.key == 'hospitality' and not section.cta_href:
                section.cta_label, section.cta_href = 'Enquire about hospitality', '/contact'
                fields.extend(['cta_label', 'cta_href'])
            if section.key == 'why-us' and not section.cta_href:
                section.cta_label, section.cta_href = 'Join Now', '/login'
                fields.extend(['cta_label', 'cta_href'])
            if section.key == 'why-us' and section.heading == 'Confidence, Built In — On Every Order.':
                section.heading = 'Why Fans Choose 1BoxOffice for Football Tickets'
                fields.append('heading')
            if section.key == 'newsletter' and section.heading == 'Subscribe & score exclusive deals':
                section.heading = 'Subscribe & Score Exclusive Football Ticket Deals!'
                fields.append('heading')
            section.save(using=alias, update_fields=fields)


class Migration(migrations.Migration):
    dependencies = [('cms', '0064_homepage_more_teams')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
