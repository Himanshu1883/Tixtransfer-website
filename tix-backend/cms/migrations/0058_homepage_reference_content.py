"""Add editable reference-layout sections without replacing existing editorial content."""
from django.db import migrations

SECTIONS = [
    ('hospitality', 'Hospitality and VIP Packages', 'HOSPITALITY', 'Explore football hospitality, Formula 1 packages and premium concert seats. Availability and inclusions vary by listing.', 'Browse hospitality', '/hospitality',
     'باقات الضيافة وكبار الشخصيات', 'الضيافة', 'استكشف ضيافة كرة القدم وباقات الفورمولا 1 والمقاعد المميزة للحفلات. يختلف التوفر والخدمات المشمولة حسب العرض.', 'استعرض باقات الضيافة'),
    ('sell-tickets', 'Got Tickets You Cannot Use?', '', 'Resell them to fans instead of letting the seat go empty.', 'Sell tickets', '/sell-tickets',
     'لديك تذاكر لا يمكنك استخدامها؟', '', 'أعد بيعها للمشجعين بدلاً من ترك المقعد فارغاً.', 'بع تذاكرك'),
    ('how-to-buy', 'From Search to Seat in Four Steps', 'How It Works', '', '', '',
     'من البحث إلى مقعدك في أربع خطوات', 'كيف تعمل الخدمة', '', ''),
]
STEPS = [
    ('Find your event', 'Search a team, match, artist or city, or browse by club and competition.', 'اعثر على فعاليتك', 'ابحث عن فريق أو مباراة أو فنان أو مدينة، أو تصفح حسب النادي والبطولة.'),
    ('Compare verified seats', 'Compare the seating section, delivery method and listed price before choosing your tickets.', 'قارن المقاعد المتاحة', 'قارن قسم الجلوس وطريقة التسليم والسعر المعروض قبل اختيار تذاكرك.'),
    ('Pay securely', 'Complete checkout using one of the supported payment methods.', 'ادفع بأمان', 'أكمل عملية الشراء باستخدام إحدى طرق الدفع المدعومة.'),
    ('Track your tickets', 'Follow your order and check the delivery instructions before the event.', 'تتبّع تذاكرك', 'تابع طلبك وراجع تعليمات التسليم قبل الفعالية.'),
]


def configure(apps, schema_editor):
    Page = apps.get_model('cms', 'SitePage')
    Section = apps.get_model('cms', 'PageSection')
    Item = apps.get_model('cms', 'SectionItem')
    alias = schema_editor.connection.alias
    for page in Page.objects.using(alias).filter(page_type='homepage'):
        hero = Section.objects.using(alias).filter(page_id=page.pk, key='hero').first()
        if hero and hero.heading in ('Buy Football, F1 & Concert Tickets', 'Buy Football, F1 & Concert Tickets testtt'):
            hero.heading = 'Buy & Sell Tickets for Sports, Concerts and Live Events'
            hero.subheading = 'A Global Marketplace for Football, F1, Festivals, Fireworks and More.'
            extra = dict(hero.extra or {})
            i18n = dict(extra.get('i18n') or {})
            i18n['ar'] = {**(i18n.get('ar') or {}), 'heading': 'اشترِ وبِع تذاكر الرياضة والحفلات والفعاليات الحية', 'subheading': 'سوق عالمي لكرة القدم والفورمولا 1 والمهرجانات والألعاب النارية والمزيد.'}
            hero.extra = {**extra, 'heading_tag': 'h1', 'subheading_tag': 'p', 'i18n': i18n}
            hero.save(using=alias, update_fields=['heading', 'subheading', 'extra'])
        for index, row in enumerate(SECTIONS):
            key, heading, subheading, body, cta, href, ar_heading, ar_subheading, ar_body, ar_cta = row
            # A hospitality destination must be configured by the admin; do not invent a live route.
            if key == 'hospitality':
                href, cta, ar_cta = '', '', ''
            section, created = Section.objects.using(alias).get_or_create(page_id=page.pk, key=key, defaults={
                'heading': heading, 'subheading': subheading, 'body': body, 'cta_label': cta, 'cta_href': href,
                'sort_order': 75 + index, 'extra': {'source': 'cms', 'i18n': {'ar': {'heading': ar_heading, 'subheading': ar_subheading, 'body': ar_body, 'cta_label': ar_cta}}},
            })
            if key == 'how-to-buy' and created:
                for step, (title, text, ar_title, ar_text) in enumerate(STEPS):
                    Item.objects.using(alias).create(section_id=section.pk, slug=f'step-{step + 1}', sort_order=step,
                        title=title, body=text, extra={'i18n': {'ar': {'title': ar_title, 'body': ar_text}}})


class Migration(migrations.Migration):
    dependencies = [('cms', '0057_homepage_big_events')]
    operations = [migrations.RunPython(configure, migrations.RunPython.noop)]
