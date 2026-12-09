from django.db import migrations

ORDER = ['hero', 'trust-strip', 'teams', 'popular-competitions', 'featured-events', 'big-events', 'stats', 'marketplace', 'brand-story', 'reviews', 'why-us', 'guides', 'seo-content', 'faq', 'newsletter']

def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    Item = apps.get_model('cms', 'SectionItem')
    for page in Page.objects.using(schema_editor.connection.alias).filter(page_type='homepage'):
        Section.objects.using(schema_editor.connection.alias).get_or_create(page_id=page.pk, key='big-events', defaults={
            'heading': 'Big Events Coming Up', 'subheading': "Don't Miss", 'sort_order': 50,
            'extra': {'source': 'catalog', 'limit': 5, 'card_layout': 'spotlight', 'card_theme': 'brand', 'i18n': {'ar': {'heading': 'أبرز الفعاليات القادمة', 'subheading': 'لا تفوّت'}}},
        })
        strip, created = Section.objects.using(schema_editor.connection.alias).get_or_create(page_id=page.pk, key='trust-strip', defaults={
            'heading': 'Why Fans Trust 1BoxOffice', 'sort_order': 10,
            'extra': {'source': 'cms', 'i18n': {'ar': {'heading': 'لماذا يثق المشجعون في 1BoxOffice'}}},
        })
        if created:
            for index, (en, ar) in enumerate([
                ('150% Money Back Guarantee', 'ضمان استرداد الأموال بنسبة 150٪'),
                ('Trusted by Fans Since 2006', 'ثقة المشجعين منذ عام 2006'),
                ('Verified Tickets From Trusted Sellers', 'تذاكر موثّقة من بائعين موثوقين'),
                ('24/7 Customer Service', 'خدمة العملاء على مدار الساعة'),
            ]):
                Item.objects.using(schema_editor.connection.alias).create(section_id=strip.pk, slug=f'trust-{index}', title=en, sort_order=index, extra={'i18n': {'ar': {'title': ar}}})
        for index, key in enumerate(ORDER):
            Section.objects.using(schema_editor.connection.alias).filter(page_id=page.pk, key=key).update(sort_order=index * 10)

    tournament_order = ['hero', 'upcoming-events', 'featured-fixtures', 'browse-teams', 'verified-reviews', 'reviews', 'intro-marketplace', 'ticket-prices-by-club', 'average-prices', 'value-tips', 'seat-guide', 'hospitality', 'away-tickets', 'delivery-entry', 'how-to-buy', 'why-us', 'stats', 'faqs', 'no-membership', 'when-on-sale', 'sold-out-guide', 'standout-matches', 'international-buyers', 'season-overview', 'previous-season', 'winners-table', 'history', 'format', 'records', 'data-source']
    for page in Page.objects.using(schema_editor.connection.alias).filter(slug='premier-league-tickets'):
        for section in Section.objects.using(schema_editor.connection.alias).filter(page_id=page.pk):
            key = (section.extra or {}).get('template_key') or section.key
            if key in tournament_order:
                section.sort_order = tournament_order.index(key) * 10
                section.save(using=schema_editor.connection.alias, update_fields=['sort_order'])

class Migration(migrations.Migration):
    dependencies = [('cms', '0056_translation_glossary')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
